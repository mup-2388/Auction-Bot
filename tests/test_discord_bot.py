"""Bot tests use mock Discord interactions and disposable server state only."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('DEMO_MODE','true')
os.environ.setdefault('COOKIE_SECURE','false')
os.environ.setdefault('DATABASE_URL','sqlite:///./test-auction.db')
os.environ.setdefault('ADMIN_IDS','1')

from app import main, store, domain
import bot


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(main,'INTERNAL_SECRET','unit-test-secret')
    monkeypatch.setattr(main,'ADMIN_IDS',{'1'})
    monkeypatch.setattr(main,'DEMO',True)
    monkeypatch.setattr(bot,'GUILD_ID',123)
    monkeypatch.setattr(bot,'ADMINS',{'1'})
    monkeypatch.setattr(bot,'FACE_HOSTS',set())
    with TestClient(main.app) as client:
        with store.transaction() as s:s.clear();s.update(store.initial())
        yield client


def interaction(uid=1,guild_id=123,name='Manager'):
    user=SimpleNamespace(id=uid,name=name,display_name=name,bot=False)
    response=SimpleNamespace(defer=AsyncMock(),send_message=AsyncMock(),edit_message=AsyncMock())
    followup=SimpleNamespace(send=AsyncMock())
    return SimpleNamespace(user=user,guild_id=guild_id,response=response,followup=followup,
                           guild=SimpleNamespace(id=guild_id),channel=SimpleNamespace())


def transport_service():
    c=httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url='http://testserver')
    return bot.EventService('http://testserver','unit-test-secret',c),c


async def invoke(command,*args,**kwargs):return await command.callback(*args,**kwargs)


def test_command_schema_and_emoji_fallbacks(monkeypatch):
    from app.bot_emojis import CUSTOM,emoji
    names={command.name for command in bot.bot.tree.get_commands()}
    assert {'join','register_manager','signup_reactions','draw','squad','player','fixtures','table','bracket','match'} <= names
    assert not {'bid','watch','wishlist','highlights'} & names
    for cmd in bot.bot.tree.get_commands():
        data=cmd.to_dict(bot.bot.tree)
        assert len(data['name'])<=32 and len(data['description'])<=100
    assert emoji('goal')=='⚽'
    monkeypatch.setitem(CUSTOM,'goal','<:goal:123456789012345678>');assert emoji('goal')=='<:goal:123456789012345678>'
    monkeypatch.setitem(CUSTOM,'goal','<@everyone>');assert emoji('goal')=='⚽'


@pytest.mark.asyncio
async def test_guild_check_and_safe_public_link(monkeypatch):
    monkeypatch.setattr(bot,'GUILD_ID',123)
    wrong=interaction(guild_id=999);assert not await bot.bot.tree.interaction_check(wrong);wrong.response.send_message.assert_awaited_once()
    right=interaction();assert await bot.bot.tree.interaction_check(right)
    monkeypatch.setattr(bot,'WEBSITE_URL','');monkeypatch.setattr(bot,'API','http://127.0.0.1:8000');assert bot.public_website_url() is None
    monkeypatch.setattr(bot,'WEBSITE_URL','https://10.0.0.1');assert bot.public_website_url() is None
    monkeypatch.setattr(bot,'WEBSITE_URL','https://example.com/app');assert bot.public_website_url()=='https://example.com/app/'
    assert len(bot.safe('*'*1024,1024))<=1024


def test_internal_bridge_secret_allowlist_and_registration(api,monkeypatch):
    headers={'x-internal-secret':'unit-test-secret'}
    payload={'actor':{'id':'2','name':'Maya'},'payload':{'user_id':'3','name':'Forged'}}
    assert api.post('/internal/action/join',json=payload).status_code==403
    assert api.post('/internal/action/bid',headers=headers,json=payload).status_code==404
    assert api.post('/internal/action/watch',headers=headers,json=payload).status_code==404
    assert api.post('/internal/action/join',headers=headers,json={'actor':{'id':'2','name':'Maya'},'payload':[]}).status_code==400
    assert api.post('/internal/action/join',headers=headers,json=payload).status_code==200
    state=api.get('/api/state').json();assert state['managers']['2']['name']=='Maya' and '3' not in state['managers']
    assert api.post('/internal/action/register',headers=headers,json=payload).status_code==403
    payload['actor']={'id':'1','name':'Organizer'}
    assert api.post('/internal/action/register',headers=headers,json=payload).status_code==200
    assert '3' in api.get('/api/state').json()['managers']
    assert api.get('/internal/trades/abc',headers=headers).status_code==400
    assert api.get('/internal/trades/2').status_code==403


def test_bridge_membership_checked_for_actor_and_targets(api,monkeypatch):
    calls=[]
    async def verify(uid):
        calls.append(str(uid))
        if str(uid)=='99':raise main.HTTPException(403,'Not in the event server.')
    monkeypatch.setattr(main,'verify_guild_member',verify);headers={'x-internal-secret':'unit-test-secret'}
    r=api.post('/internal/action/register',headers=headers,json={'actor':{'id':'1'},'payload':{'user_id':'99','name':'Not a member'}})
    assert r.status_code==403 and calls==['1','99'];assert not api.get('/api/state').json()['managers']
    calls.clear();r=api.post('/internal/action/draw',headers=headers,json={'actor':{'id':'99'},'payload':{}})
    assert r.status_code==403 and calls==['99']


def test_unsold_confirmation_is_stale_safe(api):
    headers={'x-internal-secret':'unit-test-secret'}
    with store.transaction() as s:
        domain.register(s,'1','Admin');s['managers']['1']['club']='Arsenal';domain.nominate(s,'current-0')
        current=s['lot']['id']
    data={'actor':{'id':'1'},'payload':{'expected_lot_id':'old-id'}}
    assert api.post('/internal/action/unsold',headers=headers,json=data).status_code==400
    assert api.get('/api/state').json()['lot']['status']=='live'
    data['payload']['expected_lot_id']=current
    assert api.post('/internal/action/unsold',headers=headers,json=data).status_code==200
    assert api.get('/api/state').json()['lot']['status']=='unsold'


@pytest.mark.asyncio
async def test_membership_verification_fails_closed(monkeypatch):
    monkeypatch.setattr(main,'DEMO',False);monkeypatch.setattr(main,'BOT_TOKEN','secret');monkeypatch.setattr(main,'GUILD_ID','123');main.membership_cache.clear()
    class FakeClient:
        status=200
        def __init__(self,*a,**kw):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        async def get(self,*a,**kw):return SimpleNamespace(status_code=self.status)
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    await main.verify_guild_member('7');assert main.membership_cache['7']>0
    FakeClient.status=404
    await main.verify_guild_member('7')  # Cached successful check, same five-minute policy as the website.
    with pytest.raises(main.HTTPException) as e:await main.verify_guild_member('8')
    assert e.value.status_code==403
    FakeClient.status=429
    with pytest.raises(main.HTTPException) as e:await main.verify_guild_member('9')
    assert e.value.status_code==503
    main.membership_cache.clear()


@pytest.mark.asyncio
async def test_slash_registration_draw_and_reaction_scope(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        alice=interaction(2,name='Alice');await invoke(bot.join,alice);alice.response.defer.assert_awaited_once()
        assert api.get('/api/state').json()['managers']['2']['name']=='Alice'
        admin=interaction(1,name='Organizer');u3=SimpleNamespace(id=3,name='Bob',display_name='Bob',bot=False);u4=SimpleNamespace(id=4,name='Carol',display_name='Carol',bot=False)
        class Reaction:
            def __init__(self,emoji,users):self.emoji=emoji;self._users=users;self.count=len(users)
            async def users(self,limit):
                for user in self._users[:limit]:yield user
        admin.guild.fetch_member=AsyncMock(side_effect=lambda uid:{3:u3,4:u4}[uid]);admin.channel.fetch_message=AsyncMock(return_value=SimpleNamespace(reactions=[Reaction('✅',[u3]),Reaction('❌',[u4])]))
        await invoke(bot.signup_reactions,admin,'123456789','✅')
        state=api.get('/api/state').json();assert '3' in state['managers'] and '4' not in state['managers'];assert admin.guild.fetch_member.await_count==1
        other=interaction(2);await invoke(bot.signup_reactions,other,'123456789','✅');other.response.send_message.assert_awaited_once();assert not other.response.defer.await_count
        drawer=interaction(1);choice=bot.app_commands.Choice(name='Draw all',value='all');await invoke(bot.draw,drawer,choice)
        assert all(m['club'] for m in api.get('/api/state').json()['managers'].values());drawer.followup.send.assert_awaited_once()
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_player_disambiguation_autocomplete_and_real_data(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        i=interaction(2);choices=await bot.player_autocomplete(i,'Mbapp');assert choices and choices[0].value.startswith('current-')
        assert await bot.player_autocomplete(i,'M')==[]
        p=await bot.resolve_player('current-0');assert p['name']=='Kylian Mbappé' and p['all_stats']
        with pytest.raises(bot.ServiceError,match='More than one match'):await bot.resolve_player('Messi')
        command=interaction(2);await invoke(bot.player,command,'current-0');kwargs=command.followup.send.await_args.kwargs
        assert kwargs['embed'].title.endswith('Mbappé') and kwargs['embed'].fields and kwargs['file'].filename=='player.png'
        assert all(len(f.value)<=1024 for f in kwargs['embed'].fields)
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_squad_fixtures_standings_bracket_and_permissions(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        with store.transaction() as s:
            domain.register(s,'1','Alice');domain.register(s,'2','Bob');s['managers']['1']['club']='Arsenal';s['managers']['2']['club']='Chelsea'
            s['managers']['1']['players']=[f'current-{i}' for i in range(16)];s['managers']['1']['lineup']=s['managers']['1']['players'][:11]
            s['fixtures']=[{'id':'fixture-1','home':'1','away':'2','round':1,'stage':'Knockout','group':None,'status':'finished','home_goals':1,'away_goals':1,'home_penalties':5,'away_penalties':4,'winner':'1'}];s['format']='knockout'
        i=interaction();await invoke(bot.squad,i,None);assert i.followup.send.await_args.kwargs['file'].filename=='squad.png'
        i=interaction();await invoke(bot.fixtures,i,1);assert '5–4 pens' in i.followup.send.await_args.kwargs['embed'].description
        i=interaction();await invoke(bot.bracket,i);assert i.followup.send.await_args.kwargs['file'].filename=='bracket.png'
        i=interaction();await invoke(bot.table,i,None);assert 'knockout' in i.followup.send.await_args.args[0].lower()
        i=interaction(2);await invoke(bot.auction_pause,i);assert 'Organizer' in i.followup.send.await_args.args[0]
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_announcement_whitelist_and_mentions(monkeypatch):
    channel=SimpleNamespace(send=AsyncMock(),guild=SimpleNamespace(id=123));monkeypatch.setattr(bot.bot,'get_channel',lambda _:channel);monkeypatch.setattr(bot,'CHANNEL_ID',77);monkeypatch.setattr(bot,'GUILD_ID',123)
    states=[[{'id':'a','kind':'sold','text':'old'}], [{'id':'a','kind':'sold','text':'old'},{'id':'b','kind':'sold','text':'@everyone sale'},{'id':'c','kind':'watch','text':'private watchlist'}]]
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=AsyncMock(side_effect=states)))
    if hasattr(bot.announcements,'seen'):del bot.announcements.seen
    await bot.announcements.coro();await bot.announcements.coro()
    assert channel.send.await_count==1;message=channel.send.await_args.args[0];assert 'sale' in message and 'private' not in message
    assert channel.send.await_args.kwargs['allowed_mentions'].everyone is False
    del bot.announcements.seen


def test_cards_handle_full_rosters_real_formations_and_missing_data():
    from app import cards
    from app.catalog import public_player
    from app.formations import FORMATIONS
    from PIL import Image
    players=[public_player(f'current-{i}') for i in range(16)]
    manager={'id':'1','name':'A very long manager name','club':'Arsenal','budget':600,'lineup':[p['id'] for p in players[:11]]}
    for formation in FORMATIONS:
        manager['formation']=formation
        image=Image.open(cards.squad_card(manager,players));assert image.size==(1250,1050) and image.format=='PNG'
    manager['lineup']=[];assert Image.open(cards.squad_card(manager,players)).size==(1250,1050)
    assert Image.open(cards.player_card(players[0],b'invalid image')).size==(1100,690)
    f={'stage':'Knockout','round':1,'home':'1','away':'2','status':'finished','home_goals':1,'away_goals':1,'home_penalties':5,'away_penalties':4,'winner':'1'}
    assert '5–4 pens' in cards.fixture_result(f)
    assert cards.fixture_result({'status':'finished','home_goals':None,'away_goals':None})=='—'
    assert Image.open(cards.fixtures_card([f],{'1':manager})).format=='PNG'
    assert Image.open(cards.bracket_card([f],{'1':manager})).format=='PNG'
    assert Image.open(cards.standings_card([],{})).format=='PNG'


@pytest.mark.asyncio
async def test_portrait_allowlist_fallback_and_size_limit(monkeypatch):
    from PIL import Image
    from io import BytesIO
    out=BytesIO();Image.new('RGB',(8,8),'red').save(out,format='PNG');valid=out.getvalue();seen=[]
    def handler(req):
        seen.append(str(req.url))
        if req.url.path=='/corrupt':return httpx.Response(200,headers={'content-type':'image/png'},content=b'not an image')
        if req.url.path=='/huge':return httpx.Response(200,headers={'content-type':'image/png','content-length':'2000001'},content=b'ignored')
        return httpx.Response(200,headers={'content-type':'image/png'},content=valid)
    client=httpx.AsyncClient(transport=httpx.MockTransport(handler));service=bot.EventService('http://localhost','secret',client)
    monkeypatch.setattr(bot,'FACE_HOSTS',{'faces.example'})
    try:
        assert await service.portrait({'face':'https://evil.example/pic'}) is None and not seen
        assert await service.portrait({'face':'https://faces.example/corrupt','face_fallback':'https://faces.example/ok'})==valid
        assert await service.portrait({'face':'https://faces.example/huge'}) is None
        assert await service.portrait({'face':'https://faces.example:invalid/bad'}) is None
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_confirm_owner_and_stale_player(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        with store.transaction() as s:
            domain.register(s,'1','Admin');s['managers']['1']['club']='Arsenal';domain.nominate(s,'current-0')
        view=bot.ConfirmAction(1,'unsold',{'expected_lot_id':'stale'},'done')
        intruder=interaction(2);assert not await view.interaction_check(intruder)
        owner=interaction(1);owner.message=SimpleNamespace(edit=AsyncMock());assert await view.interaction_check(owner)
        await view.children[0].callback(owner)
        assert 'changed' in owner.followup.send.await_args.args[0].lower()
        assert api.get('/api/state').json()['lot']['status']=='live'
        assert all(child.disabled for child in view.children)
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_match_quick_sim_does_not_invent_score_or_expose_minute(monkeypatch):
    state={'managers':{'1':{'club':'Arsenal'},'2':{'club':'Chelsea'}},'match':{'id':'m','home':'1','away':'2','status':'live','score':None,'minute':67,'quick_sim':{'status':'running'}}}
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=AsyncMock(return_value=state)))
    i=interaction();await invoke(bot.match,i)
    description=i.followup.send.await_args.kwargs['embed'].description
    assert 'Score unavailable' in description and '0 – 0' not in description and '67' not in description and 'Quick Sim running' in description


@pytest.mark.asyncio
async def test_queue_and_autocomplete_use_actual_state(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        with store.transaction() as s:
            domain.register(s,'1','Admin');domain.register(s,'2','Manager');s['managers']['1']['club']='Arsenal';s['managers']['2']['club']='Chelsea';domain.league_fixtures(s,'league')
        i=interaction(1);await invoke(bot.auction_queue_add,i,'current-0');assert api.get('/api/state').json()['queue']==['current-0']
        i=interaction(2);await invoke(bot.auction_queue_add,i,'current-1');assert 'Organizer' in i.followup.send.await_args.args[0];assert api.get('/api/state').json()['queue']==['current-0']
        i=interaction(1);await invoke(bot.auction_queue,i);assert 'Mbappé' in i.followup.send.await_args.kwargs['embed'].description
        choices=await bot.fixture_autocomplete(interaction(1),'Arsenal');assert choices and 'Arsenal' in choices[0].name
        i=interaction(1);await invoke(bot.auction_queue_remove,i,'current-0');assert api.get('/api/state').json()['queue']==[]
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_organizer_commands_use_server_bridge_and_target(monkeypatch):
    calls=[]
    async def action(actor,name,payload=None):calls.append((actor,name,payload));return {'ok':True}
    service=SimpleNamespace(action=action,get=AsyncMock(return_value={'match':{'id':'match-123'}}))
    monkeypatch.setattr(bot.bot,'service',service)
    i=interaction(1);await invoke(bot.quick_sim,i,bot.app_commands.Choice(name='Next goal',value='goal'),None)
    assert calls[-1][1:] == ('quick_sim',{'target':'goal','match_id':'match-123'})
    i=interaction(1);await invoke(bot.match_speed,i,bot.app_commands.Choice(name='4×',value=4));assert calls[-1][1:]==('speed',{'speed':4})


def test_api_target_membership_checked_for_web_organizer(api,monkeypatch):
    seen=[]
    async def verify(uid):
        seen.append(str(uid))
        if str(uid)=='55':raise main.HTTPException(403,'Not a guild member.')
    monkeypatch.setattr(main,'verify_guild_member',verify)
    api.post('/auth/demo/1');csrf=api.get('/api/me').json()['csrf']
    response=api.post('/api/action/register',headers={'x-csrf-token':csrf},json={'user_id':'55','name':'Not a member'})
    assert response.status_code==403 and seen==['55'] and '55' not in api.get('/api/state').json()['managers']


def test_bracket_sizes_and_recorded_winner_connectors():
    from app.cards import bracket_card
    from PIL import Image
    managers={str(i):{'club':'Arsenal'} for i in range(32)}
    for count in (1,2,4,8,16):
        fixtures=[{'id':str(i),'stage':'Knockout','round':3,'status':'finished','home':str(2*i),'away':str(2*i+1),'home_goals':1,'away_goals':1,'home_penalties':5,'away_penalties':4,'winner':str(2*i)} for i in range(count)]
        if count>1:fixtures.append({'id':'later','stage':'Knockout','round':4,'status':'scheduled','home':'0','away':'2'})
        im=Image.open(bracket_card(fixtures,managers));assert im.width>=760 and im.height>=300
        if count==4:
            assert im.getpixel((350,262))==(93,90,89)  # child 0 really did advance
            fixtures[-1]['home']='1'                   # contradict recorded winner
            assert Image.open(bracket_card(fixtures,managers)).getpixel((350,262))!=(93,90,89)
    irregular=fixtures[:3];assert Image.open(bracket_card(irregular,managers)).width==1200


@pytest.mark.asyncio
async def test_trades_disabled_default_and_private_discord_responses(api,monkeypatch):
    service,client=transport_service();monkeypatch.setattr(bot.bot,'service',service)
    try:
        with store.transaction() as s:
            domain.register(s,'1','One');domain.register(s,'2','Two');domain.register(s,'3','Three')
            s['managers']['1'].update(club='Arsenal',players=['current-0']);s['managers']['2'].update(club='Chelsea',players=['current-1'])
        other=SimpleNamespace(id=2,bot=False)
        i=interaction(1);await invoke(bot.trade,i,other,'current-0','current-1')
        assert 'disabled' in i.followup.send.await_args.args[0].lower() and i.followup.send.await_args.kwargs['ephemeral']
        with store.transaction() as s:s['trades_enabled']=True
        i=interaction(1);await invoke(bot.trade,i,other,'current-0','current-1');assert i.followup.send.await_args.kwargs['ephemeral']
        assert 'trades' not in api.get('/api/state').json()
        private=await service.trades('2');assert len(private)==1
        assert await service.trades('3')==[]
        i=interaction(2);await invoke(bot.trades,i);assert i.followup.send.await_args.kwargs['ephemeral']
        i=interaction(3);await invoke(bot.accepttrade,i,private[0]['id']);assert 'not found' in i.followup.send.await_args.args[0].lower()
        i=interaction(2);await invoke(bot.accepttrade,i,private[0]['id']);assert i.followup.send.await_args.kwargs['ephemeral']
        assert api.get('/api/state').json()['managers']['2']['players']==['current-0']
    finally:await client.aclose()


@pytest.mark.asyncio
async def test_announcements_outage_restart_and_cross_guild(monkeypatch):
    channel=SimpleNamespace(send=AsyncMock(),guild=SimpleNamespace(id=999))
    monkeypatch.setattr(bot,'GUILD_ID',123);monkeypatch.setattr(bot,'CHANNEL_ID',77);monkeypatch.setattr(bot.bot,'get_channel',lambda _:channel)
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=AsyncMock(return_value=[{'id':'new','kind':'sold','text':'sale'}])))
    if hasattr(bot.announcements,'seen'):del bot.announcements.seen
    await bot.announcements.coro();assert not hasattr(bot.announcements,'seen');channel.send.assert_not_awaited()
    channel.guild.id=123
    get=AsyncMock(side_effect=[[{'id':'old','kind':'sold','text':'old sale'}],bot.ServiceError('offline'),[{'id':'old','kind':'sold','text':'old sale'},{'id':'new','kind':'sold','text':'new sale'}]])
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=get))
    await bot.announcements.coro();await bot.announcements.coro();assert channel.send.await_count==0
    await bot.announcements.coro();assert channel.send.await_count==1 and 'new sale' in channel.send.await_args.args[0]
    del bot.announcements.seen  # A new process starts with no remembered event IDs.
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=AsyncMock(return_value=[{'id':'new','kind':'sold','text':'new sale'}])))
    await bot.announcements.coro();assert channel.send.await_count==1
    del bot.announcements.seen


def test_activity_endpoint_is_the_same_public_activity(api):
    with store.transaction() as s:domain.note(s,'Recorded sale','sold')
    assert api.get('/api/activity').json()==api.get('/api/state').json()['activity']


@pytest.mark.asyncio
async def test_announcements_bound_backlog(monkeypatch):
    channel=SimpleNamespace(send=AsyncMock(),guild=SimpleNamespace(id=123))
    monkeypatch.setattr(bot,'GUILD_ID',123);monkeypatch.setattr(bot,'CHANNEL_ID',77);monkeypatch.setattr(bot.bot,'get_channel',lambda _:channel)
    events=[{'id':str(i),'kind':'sold','text':f'sale {i}'} for i in range(45)]
    get=AsyncMock(side_effect=[[],events,events]);monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=get))
    if hasattr(bot.announcements,'seen'):del bot.announcements.seen
    await bot.announcements.coro();await bot.announcements.coro();await bot.announcements.coro()
    assert channel.send.await_count==40
    assert 'sale 5' in channel.send.await_args_list[0].args[0] and 'sale 44' in channel.send.await_args_list[-1].args[0]
    del bot.announcements.seen


def test_club_emoji_slots_match_all_draw_clubs_and_use_safe_fallbacks(monkeypatch):
    from app.bot_emojis import CLUB_CUSTOM, club_emoji
    from app.catalog import CLUBS, logo
    assert len(CLUB_CUSTOM)==32 and set(CLUB_CUSTOM)==set(CLUBS)
    assert all(logo(club) for club in CLUBS)
    assert bot.display_club('Arsenal')=='Arsenal'
    monkeypatch.setitem(CLUB_CUSTOM,'Arsenal','<:arsenal:123456789012345678>')
    assert bot.display_club('Arsenal')=='<:arsenal:123456789012345678> Arsenal'
    assert bot.club_text({'managers':{'1':{'name':'Arsenal','club':''}}},'1')=='Arsenal'
    monkeypatch.setitem(CLUB_CUSTOM,'Arsenal','<@everyone>')
    assert club_emoji('Arsenal')=='' and bot.display_club('Arsenal')=='Arsenal'
    assert bot.display_club('@everyone')=='@\u200beveryone'


@pytest.mark.asyncio
async def test_leaders_graphic_and_club_emoji_follow_real_data(monkeypatch):
    from app.bot_emojis import CLUB_CUSTOM
    from PIL import Image
    monkeypatch.setitem(CLUB_CUSTOM,'Arsenal','<:arsenal:123456789012345678>')
    state={'managers':{'1':{'club':'Arsenal'}}}
    data={'metrics':{'goals':[{'player_id':'current-0','manager_id':'1','value':5}]},'partial':{'goals':True}}
    async def get(path):return data if path=='/api/leaderboards' else state
    service=SimpleNamespace(get=get,players=AsyncMock(return_value=[{'id':'current-0','name':'Kylian Mbappé'}]))
    monkeypatch.setattr(bot.bot,'service',service)
    i=interaction();await invoke(bot.leaders,i,bot.app_commands.Choice(name='Goals',value='goals'))
    kw=i.followup.send.await_args.kwargs;assert kw['file'].filename=='leaders.png'
    assert '<:arsenal:123456789012345678> Arsenal' in kw['embed'].description
    assert 'Mbappé' in kw['embed'].description and '5' in kw['embed'].description
    assert 'incomplete' in kw['embed'].footer.text
    assert Image.open(kw['file'].fp).format=='PNG'


@pytest.mark.asyncio
async def test_leaders_graphic_failure_falls_back_to_text(monkeypatch):
    from app import cards
    data={'metrics':{'saves':[]},'partial':{'saves':False}}
    async def get(path):return data if path=='/api/leaderboards' else {'managers':{}}
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=get,players=AsyncMock(return_value=[])))
    def broken(*args):raise OSError('graphics unavailable')
    monkeypatch.setattr(cards,'leaders_card',broken)
    i=interaction();await invoke(bot.leaders,i,bot.app_commands.Choice(name='Saves',value='saves'))
    kw=i.followup.send.await_args.kwargs
    assert 'file' not in kw and 'No recorded contributions yet' in kw['embed'].description


@pytest.mark.asyncio
async def test_full_draw_text_fits_discord_with_all_custom_club_emojis(monkeypatch):
    from app.bot_emojis import CLUB_CUSTOM
    from app.catalog import CLUBS
    for club in CLUBS:monkeypatch.setitem(CLUB_CUSTOM,club,'<:abcdefghijklmnopqrstuvwxyz123456:12345678901234567890>')
    before={'managers':{str(i):{'name':f'{i}-'+('M'*75),'club':''} for i in range(32)}}
    after={'managers':{str(i):{'name':f'{i}-'+('M'*75),'club':club} for i,club in enumerate(CLUBS)}}
    monkeypatch.setattr(bot.bot,'service',SimpleNamespace(get=AsyncMock(side_effect=[before,after]),action=AsyncMock()))
    i=interaction();await invoke(bot.draw,i,bot.app_commands.Choice(name='Draw all',value='all'))
    em=i.followup.send.await_args.kwargs['embed'];content='\n'.join(field.value for field in em.fields)
    assert all(club in content for club in CLUBS)
    assert all(len(field.value)<=1024 for field in em.fields) and len(em)<=6000
