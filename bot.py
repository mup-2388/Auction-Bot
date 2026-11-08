"""Discord companion for one event. Auction bids and simulation stay on the website."""
import asyncio
import logging
import ipaddress
import os
import re
from io import BytesIO
from urllib.parse import quote, urlsplit

import discord
from discord import app_commands
from discord.ext import commands, tasks
import httpx
from dotenv import load_dotenv

from app.bot_emojis import emoji, club_emoji

load_dotenv()
LOG=logging.getLogger('auctionbot.discord')
GUILD_ID=int(os.getenv('DISCORD_GUILD_ID') or '0')
CHANNEL_ID=int(os.getenv('DISCORD_ANNOUNCEMENT_CHANNEL_ID') or '0')
ADMINS={x.strip() for x in os.getenv('ADMIN_IDS','').split(',') if x.strip()}
API=os.getenv('API_BASE_URL','http://127.0.0.1:8000').rstrip('/')
SECRET=os.getenv('INTERNAL_SECRET','')
TOKEN=os.getenv('DISCORD_TOKEN','')
WEBSITE_URL=os.getenv('WEBSITE_URL','').rstrip('/')
FACE_HOSTS={x.strip().lower() for x in os.getenv('BOT_FACE_HOSTS','ik.imagekit.io').split(',') if x.strip()}
COLOR=0xffce60
ID_RE=re.compile(r'(?:current|icon)-[0-9]+\Z')


def safe(value, limit=300):
    return discord.utils.escape_markdown(discord.utils.escape_mentions(str(value or '—')[:limit]))[:limit]


def club(s,uid):
    m=s.get('managers',{}).get(str(uid),{});return m.get('club') or m.get('name') or 'Team unavailable'


def display_club(name):
    """Badge codes apply only to Discord text, not rendered image assets."""
    badge=club_emoji(name);return (badge+' ' if badge else '')+safe(name)


def club_text(s,uid):
    m=s.get('managers',{}).get(str(uid),{})
    return display_club(m['club']) if m.get('club') else safe(m.get('name') or 'Team unavailable')


def description_lines(lines,limit=4000):
    result=[];used=0
    for line in lines:
        if used+len(line)+1>limit-45:
            result.append('… Additional entries omitted from text.');break
        result.append(line);used+=len(line)+1
    return '\n'.join(result)


def result_text(f):
    from app.cards import fixture_result
    return fixture_result(f)


def ensure_config():
    if not TOKEN or not SECRET or not GUILD_ID or not ADMINS:
        raise RuntimeError('Set DISCORD_TOKEN, INTERNAL_SECRET, DISCORD_GUILD_ID and ADMIN_IDS for the bot.')
    u=urlsplit(API)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise RuntimeError('API_BASE_URL must be a valid backend URL without credentials or a query.')
    if os.getenv('ENVIRONMENT')=='production' and (u.scheme!='https' or len(SECRET)<32):
        raise RuntimeError('Production requires an HTTPS API_BASE_URL and a long INTERNAL_SECRET.')


class ServiceError(Exception):
    pass


def valid_portrait(body):
    try:
        from PIL import Image
        image=Image.open(BytesIO(body))
        if image.width*image.height>8_000_000:return False
        image.verify();return True
    except Exception:return False


class EventService:
    def __init__(self, api=API, secret=SECRET, client=None):
        self.api=api.rstrip('/');self.secret=secret
        self.client=client or httpx.AsyncClient(timeout=httpx.Timeout(12,connect=5),follow_redirects=False)
        self.owns_client=client is None

    async def close(self):
        if self.owns_client:await self.client.aclose()

    async def request(self,method,path,**kwargs):
        try:
            response=await self.client.request(method,self.api+path,**kwargs)
            if response.status_code>=400:
                if response.status_code in (400,403,404,409):
                    try:detail=response.json().get('error') or response.json().get('detail')
                    except (ValueError,AttributeError):detail=None
                    raise ServiceError(str(detail)[:300] if isinstance(detail,str) else 'That request could not be completed.')
                raise ServiceError('The event service is temporarily unavailable.')
            return response.json()
        except (httpx.HTTPError,ValueError):
            raise ServiceError('The event service is temporarily unavailable.') from None

    async def get(self,path):return await self.request('GET',path)
    async def action(self,actor,action,payload=None):
        return await self.request('POST','/internal/action/'+action,headers={'x-internal-secret':self.secret},json={'actor':actor,'payload':payload or {}})
    async def trades(self,uid):
        return await self.request('GET','/internal/trades/'+quote(str(uid),safe=''),headers={'x-internal-secret':self.secret})
    async def players(self,ids):
        ids=list(dict.fromkeys(pid for pid in ids if ID_RE.fullmatch(str(pid))))[:100]
        return await self.get('/api/players/batch?ids='+quote(','.join(ids),safe='')) if ids else []

    async def portrait(self,player):
        """Only fetch HTTPS images from explicitly allowed hosts, with a byte/time cap."""
        for value in (player.get('face'),player.get('face_fallback')):
            if not isinstance(value,str) or len(value)>2048:continue
            try:
                u=urlsplit(value)
                if u.scheme!='https' or not u.hostname or u.hostname.lower() not in FACE_HOSTS or u.username or u.password or u.port not in (None,443):continue
            except ValueError:continue
            try:
                async with self.client.stream('GET',value,timeout=3,follow_redirects=False) as response:
                    if response.status_code!=200 or not response.headers.get('content-type','').lower().startswith('image/'):continue
                    if int(response.headers.get('content-length','0') or 0)>2_000_000:continue
                    parts=[];length=0
                    async for chunk in response.aiter_bytes():
                        length+=len(chunk)
                        if length>2_000_000:break
                        parts.append(chunk)
                    if length<=2_000_000 and parts:
                        body=b''.join(parts)
                        if await asyncio.to_thread(valid_portrait,body):return body
            except (httpx.HTTPError,ValueError):continue
        return None


async def squad_portraits(service,players):
    # A slow image host must not make Discord commands hang indefinitely.
    semaphore=asyncio.Semaphore(4)
    async def fetch(p):
        async with semaphore:return p['id'],await service.portrait(p)
    tasks=[asyncio.create_task(fetch(p)) for p in players[:11]]
    try:
        done,pending=await asyncio.wait(tasks,timeout=6) if tasks else (set(),set())
        return {pid:body for task in done if not task.cancelled() and not task.exception() for pid,body in [task.result()] if body}
    finally:
        for task in tasks:
            if not task.done():task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)


class EventTree(app_commands.CommandTree):
    async def interaction_check(self,interaction):
        if interaction.guild_id!=GUILD_ID or not GUILD_ID:
            await interaction.response.send_message('Use this command in the event server.',ephemeral=True)
            return False
        return True


class EventBot(commands.Bot):
    def __init__(self):
        intents=discord.Intents.default();intents.members=True
        super().__init__(command_prefix='!',intents=intents,tree_cls=EventTree,allowed_mentions=discord.AllowedMentions.none())
        self.service=None

    async def setup_hook(self):
        self.service=EventService()
        guild=discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)  # Once per process start, not on every reconnect.
        if CHANNEL_ID and not announcements.is_running():announcements.start()

    async def close(self):
        if announcements.is_running():announcements.cancel()
        if self.service:await self.service.close()
        await super().close()


bot=EventBot()


def actor(interaction):
    return {'id':str(interaction.user.id),'name':str(getattr(interaction.user,'display_name','') or interaction.user.name)[:80]}


def organizer(interaction):return str(interaction.user.id) in ADMINS


async def defer(interaction,private=False):
    await interaction.response.defer(ephemeral=private,thinking=True)


async def failed(interaction,exc):
    if isinstance(exc,ServiceError):message=str(exc)
    else:
        LOG.warning('Command failed (%s)',type(exc).__name__);message='Could not complete that request. Please try again.'
    await interaction.followup.send(message,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())


async def simple_action(interaction,name,payload=None,success='Done.'):
    await defer(interaction,True)
    try:
        await bot.service.action(actor(interaction),name,payload)
        await interaction.followup.send(success,ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


def embed(title,description=''):
    return discord.Embed(title=str(title)[:256],description=str(description)[:4096],color=COLOR)


def image_file(buffer,name):return discord.File(buffer,filename=name)


def public_website_url():
    # Never direct Discord users to the bot's localhost/private backend address.
    value=WEBSITE_URL or API
    try:
        u=urlsplit(value)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:return None
        host=u.hostname.lower()
        if host=='localhost' or host.endswith(('.localhost','.local','.internal')):return None
        try:
            if not ipaddress.ip_address(host).is_global:return None
        except ValueError:pass
        return value.rstrip('/')+'/'
    except ValueError:return None


def link_view():
    url=public_website_url()
    if not url:return None
    view=discord.ui.View(timeout=None);view.add_item(discord.ui.Button(label='Open website',style=discord.ButtonStyle.link,url=url));return view


def field_lines(lines,empty):
    result=''
    for line in lines:
        addition=('\n' if result else '')+line
        if len(result)+len(addition)>1000:
            return result+'\n…' if result else line[:1000]+'…'
        result+=addition
    return result or empty


async def card_send(interaction,em,fn,name,*args):
    try:
        image=await asyncio.to_thread(fn,*args)
        em.set_image(url='attachment://'+name)
        await interaction.followup.send(embed=em,file=image_file(image,name),view=link_view(),allowed_mentions=discord.AllowedMentions.none())
    except Exception as exc:
        # Data remains readable if graphics fail or the channel cannot attach files.
        LOG.warning('Card unavailable (%s)',type(exc).__name__)
        em.set_image(url=None)
        await interaction.followup.send(embed=em,view=link_view(),allowed_mentions=discord.AllowedMentions.none())


async def resolve_player(value):
    value=value.strip()
    if ID_RE.fullmatch(value):return await bot.service.get('/api/players/'+quote(value,safe=''))
    if not value:raise ServiceError('Enter a player name or ID.')
    result=await bot.service.get('/api/players?q='+quote(value,safe='')+'&limit=10')
    items=result.get('players',[])
    if not items:raise ServiceError('No player found.')
    if result.get('total',len(items))>1:
        options='\n'.join(f"`{safe(p['id'])}` · {safe(p['name'])} · {safe(p.get('club'))} · {p.get('ovr','—')} OVR" for p in items)
        raise ServiceError('More than one match. Pick from autocomplete or use a player ID:\n'+options)
    return await bot.service.get('/api/players/'+quote(items[0]['id'],safe=''))


async def player_autocomplete(interaction,current):
    if interaction.guild_id!=GUILD_ID or not bot.service or len(current.strip())<2:return []
    try:
        data=await asyncio.wait_for(bot.service.get('/api/players?q='+quote(current.strip(),safe='')+'&limit=25'),timeout=2)
        return [app_commands.Choice(name=f"{p['name']} · {p.get('club') or '—'} · {p.get('ovr','—')}"[:100],value=p['id']) for p in data.get('players',[])[:25]]
    except Exception:return []


@bot.event
async def on_ready():LOG.info('Discord bot connected as %s',bot.user)


@bot.tree.command(name='event_help',description='Show the event commands and website link.')
async def event_help(interaction:discord.Interaction):
    em=embed('AuctionBot commands','Bidding, private watchlists and the match simulation are on the website.')
    em.add_field(name='Managers',value='`/join` · `/balance` · `/squad` · `/player`',inline=False)
    em.add_field(name='Competition',value='`/fixtures` · `/table` · `/bracket` · `/match` · `/leaders`',inline=False)
    em.add_field(name='Registration and draw',value='`/register_manager` · `/signup_reactions` · `/draw`',inline=False)
    em.add_field(name='Auction organizer',value='`/auction_queue` · `/auction_queue_add` · `/auction_queue_remove` · `/auction_nominate` · `/auction_next` · `/auction_pause` · `/auction_resume` · `/auction_unsold` · `/auction_undo`',inline=False)
    em.add_field(name='Competition organizer',value='`/competition_create` · `/competition_advance` · `/match_start` · `/match_pause` · `/match_resume` · `/match_speed` · `/quick_sim`',inline=False)
    em.add_field(name='Trades (when enabled)',value='`/trade` · `/trades` · `/accepttrade` · `/rejecttrade`',inline=False)
    await interaction.response.send_message(embed=em,view=link_view(),ephemeral=True)


@bot.tree.command(name='join',description='Register yourself as a manager in this event.')
async def join(interaction:discord.Interaction):
    if interaction.user.bot:return await interaction.response.send_message('Bots cannot register as managers.',ephemeral=True)
    await simple_action(interaction,'join',success='You are registered. An organizer can draw your club.')


@bot.tree.command(name='register_manager',description='Organizer: register a server member as a manager.')
async def register_manager(interaction:discord.Interaction,member:discord.Member):
    if member.bot:return await interaction.response.send_message('Bots cannot register as managers.',ephemeral=True)
    await simple_action(interaction,'register',{'user_id':str(member.id),'name':member.display_name},f'Registered {safe(member.display_name)}.')


@bot.tree.command(name='signup_reactions',description='Organizer: register members who reacted to a signup message.')
@app_commands.describe(message_id='Message ID in this channel',reaction='Exact reaction, for example ✅ or a custom emoji')
async def signup_reactions(interaction:discord.Interaction,message_id:str,reaction:str='✅'):
    if not organizer(interaction):return await interaction.response.send_message('Organizer access required.',ephemeral=True)
    if not message_id.isdigit() or len(message_id)>20:return await interaction.response.send_message('Enter a valid message ID.',ephemeral=True)
    await defer(interaction,True)
    try:
        msg=await interaction.channel.fetch_message(int(message_id));chosen=next((r for r in msg.reactions if str(r.emoji)==reaction),None)
        if not chosen:return await interaction.followup.send('That reaction is not on the message.',ephemeral=True)
        state=await bot.service.get('/api/state');known=set(state.get('managers',{}));successes=[];skipped=[];full=False
        async for user in chosen.users(limit=100):
            if user.bot:continue
            if str(user.id) in known:
                skipped.append(safe(getattr(user,'display_name',user.name),80)+': Already registered.');continue
            if len(known)>=32:full=True;break
            try:
                member=await interaction.guild.fetch_member(user.id)
                if member.bot:continue
                await bot.service.action(actor(interaction),'register',{'user_id':str(member.id),'name':member.display_name})
                successes.append(safe(member.display_name,80));known.add(str(member.id))
            except (discord.NotFound,discord.Forbidden,discord.HTTPException,ServiceError) as exc:
                skipped.append(safe(getattr(user,'display_name',user.name),80)+': '+(safe(str(exc),100) if isinstance(exc,ServiceError) else 'Could not verify membership.'))
        text=f'Registered {len(successes)} manager(s).'
        if successes:text+='\n'+', '.join(successes)
        if skipped:text+='\nSkipped: '+'; '.join(skipped[:10])
        if full:text+='\nThe event has reached its 32-manager limit.'
        elif chosen.count>100:text+='\nOnly the first 100 reactions were checked; review the rest separately.'
        await interaction.followup.send(text[:1900],ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='draw',description='Organizer: draw the next club or draw all clubs.')
@app_commands.choices(mode=[app_commands.Choice(name='Draw next',value='one'),app_commands.Choice(name='Draw all',value='all')])
async def draw(interaction:discord.Interaction,mode:app_commands.Choice[str]):
    await defer(interaction,True)
    try:
        before=await bot.service.get('/api/state');await bot.service.action(actor(interaction),'draw',{'all':mode.value=='all'});after=await bot.service.get('/api/state')
        assigned=[m for uid,m in after['managers'].items() if m.get('club') and not before['managers'].get(uid,{}).get('club')]
        lines=[f"**{safe(m['name'],60)}**  →  {display_club(m['club'])}" for m in assigned]
        em=embed(f'{emoji("draw")} Club draw','Draw completed; refresh to see the assignments.' if not lines else '')
        groups=[];current=[];length=0
        for line in lines:
            if length+len(line)+1>1000:groups.append('\n'.join(current));current=[];length=0
            current.append(line);length+=len(line)+1
        if current:groups.append('\n'.join(current))
        for i,group in enumerate(groups):em.add_field(name='Assignments' if i==0 else 'Assignments continued',value=group,inline=False)
        await interaction.followup.send(embed=em,ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='balance',description='See a registered manager’s remaining auction budget.')
async def balance(interaction:discord.Interaction,member:discord.Member|None=None):
    await defer(interaction,True)
    try:
        s=await bot.service.get('/api/state');m=s['managers'].get(str((member or interaction.user).id))
        if not m:raise ServiceError('That manager is not registered.')
        await interaction.followup.send(embed=embed('Auction budget',f"**{club_text(s,(member or interaction.user).id)}**\n{m['budget']:,}M remaining · {len(m['players'])}/16 players"),ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='squad',description='Show a manager’s saved formation, squad and budget.')
async def squad(interaction:discord.Interaction,member:discord.Member|None=None):
    await defer(interaction)
    try:
        from app.cards import squad_card
        s=await bot.service.get('/api/state');m=s['managers'].get(str((member or interaction.user).id))
        if not m:raise ServiceError('That manager is not registered.')
        players=await bot.service.players(m.get('players',[]));by_id={p['id']:p for p in players};lineup=m.get('lineup') or []
        starters=[by_id[pid] for pid in lineup if pid in by_id];bench=[p for p in players if p['id'] not in lineup]
        em=embed(f"{emoji('ball')} {club_text(s,(member or interaction.user).id)} · Squad",f"{safe(m['name'])} · {safe(m.get('formation') or 'No formation')} · {m['budget']:,}M remaining")
        em.add_field(name='Starting XI' if len(lineup)==11 else 'Starting XI not saved',value=field_lines([f"{safe(p['name'])} · {safe(p.get('position'))} · {p.get('ovr','—')}" for p in starters], 'Set the lineup on the website.'),inline=False)
        if len(lineup)==11:em.add_field(name='Bench',value=field_lines([f"{safe(p['name'])} · {safe(p.get('position'))}" for p in bench], 'No bench recorded.'),inline=False)
        elif players:em.add_field(name='Owned players',value=field_lines([safe(p['name']) for p in players],'No players recorded.'),inline=False)
        portraits=await squad_portraits(bot.service,starters)
        await card_send(interaction,em,squad_card,'squad.png',m,players,portraits)
    except Exception as exc:await failed(interaction,exc)


def split_attributes(stats):
    values=[f"{re.sub(r'(?<=[a-z])(?=[A-Z])',' ',str(k))}: {v}" for k,v in stats.items()]
    groups=[];current=''
    for value in values:
        part=(' · ' if current else '')+value
        if len(current)+len(part)>950:groups.append(current);current=value
        else:current+=part
    if current:groups.append(current)
    return groups[:5]


@bot.tree.command(name='player',description='Find a player and view their detailed FL26 attributes.')
@app_commands.autocomplete(query=player_autocomplete)
async def player(interaction:discord.Interaction,query:str):
    await defer(interaction)
    try:
        from app.cards import player_card
        p=await resolve_player(query);em=embed(f"{emoji('ball')} {safe(p['name'])}",f"**{p.get('ovr','—')} OVR · {safe(p.get('position'))}** · {safe(p.get('club'))} · {safe(p.get('country'))}\nID: `{safe(p['id'])}`\n{safe(p.get('data_note'))}")
        if p.get('face') and urlsplit(p['face']).scheme=='https':em.set_thumbnail(url=p['face'])
        for i,chunk in enumerate(split_attributes(p.get('all_stats') or {})):em.add_field(name='Detailed attributes' if i==0 else 'Attributes continued',value=safe(chunk,1024),inline=False)
        if p.get('skills'):em.add_field(name='Recorded skills',value=safe(' · '.join(p['skills']),1024),inline=False)
        portrait=await bot.service.portrait(p)
        await card_send(interaction,em,player_card,'player.png',p,portrait)
    except Exception as exc:await failed(interaction,exc)


def selected_fixtures(s,round_no=None):
    fs=s.get('fixtures') or []
    if round_no is None:
        active=[f for f in fs if f.get('status')=='live'] or [f for f in fs if f.get('status')=='scheduled']
        if active:round_no=min(f['round'] for f in active)
        elif fs:round_no=max(f['round'] for f in fs)
    return round_no,[f for f in fs if f.get('round')==round_no]


@bot.tree.command(name='fixtures',description='Show a matchday’s fixtures and recorded results.')
async def fixtures(interaction:discord.Interaction,matchday:app_commands.Range[int,1,100]|None=None):
    await defer(interaction)
    try:
        from app.cards import fixtures_card
        s=await bot.service.get('/api/state');day,fs=selected_fixtures(s,matchday)
        if not fs:raise ServiceError('No fixtures for that matchday.' if matchday else 'No fixtures have been created yet.')
        live=s.get('match') or {};score=live.get('score')
        if live.get('quick_sim',{}).get('status')!='running' and isinstance(score,(list,tuple)) and len(score)==2 and all(type(n) is int for n in score):
            fs=[{**f,'home_goals':score[0],'away_goals':score[1]} if f.get('id')==live.get('fixture_id') and f.get('status')=='live' else f for f in fs]
        lines=[f"{club_text(s,f['home'])} **{safe(result_text(f))}** {club_text(s,f['away'])} · {safe(f.get('stage'))}{' '+safe(f['group']) if f.get('group') else ''}" for f in fs]
        em=embed(f'{emoji("ball")} Matchday {day}',description_lines(lines));await card_send(interaction,em,fixtures_card,'fixtures.png',fs,s['managers'],f'MATCHDAY {day}')
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='table',description='Show league standings or a group table.')
async def table(interaction:discord.Interaction,group:str|None=None):
    await defer(interaction)
    try:
        from app.cards import standings_card
        s=await bot.service.get('/api/state');groups=s.get('group_tables') or {}
        if groups:
            key=(group or sorted(groups)[0]).upper().strip()
            if key not in groups:raise ServiceError('Choose an available group: '+', '.join(sorted(groups)))
            rows=groups[key];title='GROUP '+key
        else:
            if group:raise ServiceError('This competition has no group tables.')
            if s.get('format')=='knockout':raise ServiceError('This is a knockout competition. Use /bracket.')
            rows=s.get('standings') or [];title='STANDINGS'
        if not rows:raise ServiceError('No standings are available yet.')
        lines=[f"{i+1}. {club_text(s,r['manager_id'])} · **{r['points']} pts** · {r['played']} played · GD {r['gf']-r['ga']:+d}" for i,r in enumerate(rows)]
        em=embed(f'{emoji("trophy")} {title.title()}',description_lines(lines));await card_send(interaction,em,standings_card,'standings.png',rows,s['managers'],title)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='bracket',description='Show the recorded knockout bracket.')
async def bracket(interaction:discord.Interaction):
    await defer(interaction)
    try:
        from app.cards import bracket_card
        s=await bot.service.get('/api/state');fs=[f for f in s.get('fixtures',[]) if f.get('stage')=='Knockout']
        if not fs:raise ServiceError('No knockout fixtures have been created yet.')
        lines=[f"R{f['round']} · {club_text(s,f['home'])} **{safe(result_text(f))}** {club_text(s,f['away'])}" for f in fs]
        em=embed(f'{emoji("trophy")} Knockout bracket',description_lines(lines));await card_send(interaction,em,bracket_card,'bracket.png',fs,s['managers'])
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='match',description='Show the current or most recent match status and score.')
async def match(interaction:discord.Interaction):
    await defer(interaction)
    try:
        s=await bot.service.get('/api/state');m=s.get('match')
        if not m:raise ServiceError('No match is active or recorded in Match Centre.')
        home=club_text(s,m['home']);away=club_text(s,m['away']);score=m.get('score')
        score_text=f'{score[0]} – {score[1]}' if isinstance(score,(list,tuple)) and len(score)==2 and all(type(n) is int for n in score) else 'Score unavailable'
        status=str(m.get('status') or 'unknown').upper();description=f"**{home}  {score_text}  {away}**\n{status}"
        if m.get('quick_sim',{}).get('status')=='running':description+=' · Quick Sim running'
        elif m.get('status') in ('live','paused'):description+=f" · {int(m.get('minute') or 0)}′"
        em=embed(f'{emoji("ball")} Match Centre',description)
        if m.get('status')=='finished' and m.get('fixture_id'):
            try:
                report=await bot.service.get('/api/matches/'+quote(m['fixture_id'],safe=''))
                shoot=report.get('shootout') or {};ps=shoot.get('score')
                if isinstance(ps,list) and len(ps)==2:em.add_field(name='Penalty shootout',value=f'{ps[0]} – {ps[1]}',inline=False)
            except ServiceError:pass
        em.set_footer(text='Open the website for the live simulation and full report.')
        await interaction.followup.send(embed=em,view=link_view())
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='leaders',description='Show recorded player goals, assists, tackles or saves.')
@app_commands.choices(metric=[app_commands.Choice(name=x.title(),value=x) for x in ('goals','assists','tackles','saves')])
async def leaders(interaction:discord.Interaction,metric:app_commands.Choice[str]):
    await defer(interaction)
    try:
        from app.cards import leaders_card
        data=await bot.service.get('/api/leaderboards');s=await bot.service.get('/api/state');rows=data['metrics'].get(metric.value,[])[:10];players=await bot.service.players([x['player_id'] for x in rows]);names={p['id']:p['name'] for p in players}
        lines=[f"{i+1}. **{safe(names.get(r['player_id'],r['player_id']))}** · {club_text(s,r['manager_id'])} · {r['value']}" for i,r in enumerate(rows)]
        partial=bool(data.get('partial',{}).get(metric.value))
        em=embed(metric.name+' leaders',description_lines(lines) or 'No recorded contributions yet.')
        if partial:em.set_footer(text='Some older match records are incomplete; totals may be partial.')
        await card_send(interaction,em,leaders_card,'leaders.png',rows,s['managers'],players,metric.name,partial)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='auction_pause',description='Organizer: pause the website auction or next-lot transition.')
async def auction_pause(interaction:discord.Interaction):await simple_action(interaction,'pause_auction',success='Auction paused.')
@bot.tree.command(name='auction_resume',description='Organizer: resume the website auction.')
async def auction_resume(interaction:discord.Interaction):await simple_action(interaction,'resume_auction',success='Auction resumed.')
@bot.tree.command(name='auction_next',description='Organizer: start the next queued player.')
async def auction_next(interaction:discord.Interaction):await simple_action(interaction,'queue_next',success='Next queued player started on the website.')
@bot.tree.command(name='auction_queue',description='View the players waiting in the auction queue.')
async def auction_queue(interaction:discord.Interaction):
    await defer(interaction,True)
    try:
        s=await bot.service.get('/api/state');ids=s.get('queue',[]);players=await bot.service.players(ids[:100]);by_id={p['id']:p for p in players}
        lines=[f"{i+1}. {safe(by_id.get(pid,{}).get('name') or pid)} · `{safe(pid)}`" for i,pid in enumerate(ids[:30])]
        if len(ids)>30:lines.append(f'… and {len(ids)-30} more.')
        await interaction.followup.send(embed=embed('Auction queue','\n'.join(lines) or 'The queue is empty.'),ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='auction_queue_add',description='Organizer: add a player to the auction queue.')
@app_commands.autocomplete(query=player_autocomplete)
async def auction_queue_add(interaction:discord.Interaction,query:str):
    await defer(interaction,True)
    try:
        p=await resolve_player(query);await bot.service.action(actor(interaction),'queue_add',{'player_id':p['id']});await interaction.followup.send(f"Added **{safe(p['name'])}** to the queue.",ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='auction_queue_remove',description='Organizer: remove a player from the auction queue by ID.')
async def auction_queue_remove(interaction:discord.Interaction,player_id:str):
    await simple_action(interaction,'queue_remove',{'player_id':player_id},'Player removed from the queue.')


@bot.tree.command(name='auction_nominate',description='Organizer: nominate a player for the website auction.')
@app_commands.autocomplete(query=player_autocomplete)
async def auction_nominate(interaction:discord.Interaction,query:str):
    await defer(interaction,True)
    try:
        p=await resolve_player(query);await bot.service.action(actor(interaction),'nominate',{'player_id':p['id']});await interaction.followup.send(f"Nominated **{safe(p['name'])}** on the website.",ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


class ConfirmAction(discord.ui.View):
    def __init__(self,owner,action,payload,success):
        super().__init__(timeout=60);self.owner=owner;self.action=action;self.payload=payload;self.success=success;self.busy=False;self.message=None
    async def interaction_check(self,interaction):
        if interaction.guild_id!=GUILD_ID or interaction.user.id!=self.owner:
            await interaction.response.send_message('Only the requesting organizer can confirm.',ephemeral=True);return False
        return True
    @discord.ui.button(label='Confirm',style=discord.ButtonStyle.danger)
    async def confirm(self,interaction,button):
        if self.busy:return await interaction.response.send_message('Already processing.',ephemeral=True)
        self.busy=True;await interaction.response.defer(ephemeral=True,thinking=True)
        try:
            await bot.service.action(actor(interaction),self.action,self.payload)
            await interaction.followup.send(self.success,ephemeral=True)
        except Exception as exc:await failed(interaction,exc)
        finally:
            for item in self.children:item.disabled=True
            try:await interaction.message.edit(view=self)
            except discord.HTTPException:pass
            self.stop()
    @discord.ui.button(label='Cancel',style=discord.ButtonStyle.secondary)
    async def cancel(self,interaction,button):
        await interaction.response.edit_message(content='Cancelled.',view=None);self.stop()
    async def on_timeout(self):
        for item in self.children:item.disabled=True
        if self.message:
            try:await self.message.edit(view=self)
            except discord.HTTPException:pass


async def confirmation(interaction,kind):
    if not organizer(interaction):return await interaction.response.send_message('Organizer access required.',ephemeral=True)
    await defer(interaction,True)
    try:
        s=await bot.service.get('/api/state')
        if kind=='unsold':
            lot=s.get('lot')
            if not lot or lot.get('status') not in ('live','paused'):raise ServiceError('No active player to mark unsold.')
            p=await bot.service.get('/api/players/'+quote(lot['player_id'],safe=''));action='unsold';payload={'expected_lot_id':lot['id']};question=f"Mark **{safe(p['name'])}** unsold?";success='Player marked unsold.'
        else:
            sale=(s.get('sold') or [])[-1:]
            if not sale:raise ServiceError('No sale to undo.')
            sale=sale[0];p=await bot.service.get('/api/players/'+quote(sale['player_id'],safe=''));action='undo_sale';payload={'lot_id':sale['lot_id']};question=f"Undo the sale of **{safe(p['name'])}** for {sale['price']}M?";success='Sale reversed and refunded.'
        view=ConfirmAction(interaction.user.id,action,payload,success);view.message=await interaction.followup.send(question,view=view,ephemeral=True,wait=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='auction_unsold',description='Organizer: confirm marking the current player unsold.')
async def auction_unsold(interaction:discord.Interaction):await confirmation(interaction,'unsold')
@bot.tree.command(name='auction_undo',description='Organizer: confirm reversing the latest sale.')
async def auction_undo(interaction:discord.Interaction):await confirmation(interaction,'undo')


@bot.tree.command(name='competition_create',description='Organizer: create fixtures for the registered clubs.')
@app_commands.choices(format=[app_commands.Choice(name=n,value=v) for n,v in [('League','league'),('Double league','double'),('Knockout','knockout'),('Groups','groups'),('League and playoffs','playoffs')]])
async def competition_create(interaction:discord.Interaction,format:app_commands.Choice[str]):await simple_action(interaction,'create_fixtures',{'format':format.value},'Fixtures created.')
@bot.tree.command(name='competition_advance',description='Organizer: advance the competition when eligible.')
async def competition_advance(interaction:discord.Interaction):await simple_action(interaction,'advance',success='Competition advanced.')
async def fixture_autocomplete(interaction,current):
    if interaction.guild_id!=GUILD_ID or not bot.service:return []
    try:
        s=await asyncio.wait_for(bot.service.get('/api/state'),timeout=2);query=current.casefold().strip();choices=[]
        for f in s.get('fixtures',[]):
            if f.get('status')!='scheduled':continue
            label=f"R{f.get('round')} · {club(s,f.get('home'))} vs {club(s,f.get('away'))}"
            if query and query not in (label+' '+str(f['id'])).casefold():continue
            choices.append(app_commands.Choice(name=label[:100],value=str(f['id'])))
            if len(choices)==25:break
        return choices
    except Exception:return []


@bot.tree.command(name='match_start',description='Organizer: start a scheduled fixture by ID.')
@app_commands.autocomplete(fixture_id=fixture_autocomplete)
async def match_start(interaction:discord.Interaction,fixture_id:str):await simple_action(interaction,'start_match',{'fixture_id':fixture_id},'Match started on the website.')
@bot.tree.command(name='match_pause',description='Organizer: pause the current match.')
async def match_pause(interaction:discord.Interaction):await simple_action(interaction,'pause_match',success='Match paused.')
@bot.tree.command(name='match_resume',description='Organizer: resume the current match.')
async def match_resume(interaction:discord.Interaction):await simple_action(interaction,'resume_match',success='Match resumed.')
@bot.tree.command(name='match_speed',description='Organizer: set the simulation speed.')
@app_commands.choices(speed=[app_commands.Choice(name=f'{n}×',value=n) for n in (1,2,4)])
async def match_speed(interaction:discord.Interaction,speed:app_commands.Choice[int]):await simple_action(interaction,'speed',{'speed':speed.value},f'Match speed set to {speed.value}×.')
@bot.tree.command(name='quick_sim',description='Organizer: simulate to full time, the next goal or half-time.')
@app_commands.autocomplete(fixture_id=fixture_autocomplete)
@app_commands.choices(target=[app_commands.Choice(name=n,value=v) for n,v in [('Full time','fulltime'),('Next goal','goal'),('Half-time','halftime')]])
async def quick_sim(interaction:discord.Interaction,target:app_commands.Choice[str],fixture_id:str|None=None):
    await defer(interaction,True)
    try:
        payload={'target':target.value}
        if fixture_id:payload['fixture_id']=fixture_id
        else:
            s=await bot.service.get('/api/state');m=s.get('match')
            if not m:raise ServiceError('No active match. Supply a scheduled fixture ID.')
            payload['match_id']=m['id']
        await bot.service.action(actor(interaction),'quick_sim',payload);await interaction.followup.send('Quick Sim started. Follow progress on the website.',ephemeral=True)
    except Exception as exc:await failed(interaction,exc)


@bot.tree.command(name='trade',description='Offer a player swap when trading is enabled. Use player IDs.')
async def trade(interaction:discord.Interaction,other:discord.Member,give_id:str,receive_id:str):
    await defer(interaction,True)
    try:
        data=await bot.service.action(actor(interaction),'trade_offer',{'other':str(other.id),'give':give_id,'receive':receive_id});await interaction.followup.send(f"Trade offer created: `{safe(data.get('id'))}`",ephemeral=True)
    except Exception as exc:await failed(interaction,exc)
@bot.tree.command(name='trades',description='View your pending player-swap offers.')
async def trades(interaction:discord.Interaction):
    await defer(interaction,True)
    try:
        items=await bot.service.trades(interaction.user.id)
        lines=[f"`{safe(t['id'])}` · {safe(t['from'])} offers `{safe(t['give'])}` for `{safe(t['receive'])}`" for t in items[:20]]
        await interaction.followup.send('\n'.join(lines) or 'No pending trades.',ephemeral=True)
    except Exception as exc:await failed(interaction,exc)
@bot.tree.command(name='accepttrade',description='Accept a pending trade by ID.')
async def accepttrade(interaction:discord.Interaction,trade_id:str):await simple_action(interaction,'trade_accept',{'trade_id':trade_id},'Trade accepted.')
@bot.tree.command(name='rejecttrade',description='Reject a pending trade by ID.')
async def rejecttrade(interaction:discord.Interaction,trade_id:str):await simple_action(interaction,'trade_reject',{'trade_id':trade_id},'Trade rejected.')


@tasks.loop(seconds=5)
async def announcements():
    """Best effort only: startup baselines old events and backlogs are bounded."""
    try:
        channel=bot.get_channel(CHANNEL_ID)
        if channel is None:channel=await bot.fetch_channel(CHANNEL_ID)
        if getattr(getattr(channel,'guild',None),'id',None)!=GUILD_ID:
            LOG.warning('Announcement channel is not in the configured event server');return
        events=await bot.service.get('/api/activity')
        if not hasattr(announcements,'seen'):
            announcements.seen={x['id'] for x in events};return
        unseen=[event for event in events if event['id'] not in announcements.seen]
        # Avoid flooding a channel after a long outage; older activity stays on the website.
        announceable=[e for e in unseen if e.get('kind') in ('sold','unsold','match','champion','draw')]
        chosen={e['id'] for e in announceable[-40:]}
        if len(announceable)>40:LOG.warning('Skipping older announcements after a backlog')
        for event in unseen:
            if event['id'] in chosen:
                symbol=emoji({'sold':'sold','unsold':'unsold','match':'ball','champion':'trophy','draw':'draw'}[event['kind']])
                await channel.send(f"{symbol} {safe(event.get('text'),500)}",allowed_mentions=discord.AllowedMentions.none())
            announcements.seen.add(event['id'])
        announcements.seen.intersection_update({x['id'] for x in events})
    except Exception as exc:LOG.warning('Announcement polling failed (%s)',type(exc).__name__)

@announcements.before_loop
async def before_announcements():await bot.wait_until_ready()


if __name__=='__main__':
    ensure_config();logging.basicConfig(level=logging.INFO);bot.run(TOKEN,log_handler=None)
