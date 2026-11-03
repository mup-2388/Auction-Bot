import asyncio

import httpx
import pytest
from app import main


def configure(monkeypatch, payload=None, status=200, error=None):
    monkeypatch.setattr(main,'DEMO',False)
    monkeypatch.setattr(main,'GUILD_ID','987654321')
    monkeypatch.setattr(main,'BOT_TOKEN','server-secret')
    monkeypatch.setattr(main.store,'read',lambda:{'managers':{'123456789':{'name':'Manager'}}})
    main.manager_avatar_cache.clear()
    calls=[]
    class Response:
        status_code=status
        def json(self): return payload
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,url,headers):
            calls.append((url,headers))
            if error:raise error
            return Response()
    monkeypatch.setattr(main.httpx,'AsyncClient',Client)
    return calls


def test_guild_avatar_is_built_from_verified_discord_response_and_cached(monkeypatch):
    calls=configure(monkeypatch,{'user':{'id':'123456789','avatar':'1'*32},'avatar':'a_'+'2'*32})
    response=asyncio.run(main.manager_avatar('123456789'))
    assert response.status_code==307
    assert response.headers['location']=='https://cdn.discordapp.com/guilds/987654321/users/123456789/avatars/a_'+'2'*32+'.png?size=128'
    assert calls[0][0]=='https://discord.com/api/v10/guilds/987654321/members/123456789'
    assert calls[0][1]['Authorization']=='Bot server-secret'
    assert asyncio.run(main.manager_avatar('123456789')).headers['location']==response.headers['location']
    assert len(calls)==1


def test_global_avatar_and_invalid_or_missing_data_use_safe_fallback(monkeypatch):
    configure(monkeypatch,{'user':{'id':'123456789','avatar':'f'*32}})
    assert asyncio.run(main.manager_avatar('123456789')).headers['location']=='https://cdn.discordapp.com/avatars/123456789/'+'f'*32+'.png?size=128'
    configure(monkeypatch,{'user':{'id':'123456789','avatar':None,'discriminator':'0'}})
    assert asyncio.run(main.manager_avatar('123456789')).headers['location']==f"https://cdn.discordapp.com/embed/avatars/{(123456789>>22)%6}.png"
    for data in ({'user':{'id':'123456789','avatar':'../../bad'}}, {'user':{'id':'other','avatar':'f'*32}}, [], None):
        configure(monkeypatch,data)
        response=asyncio.run(main.manager_avatar('123456789'))
        assert response.status_code==200 and response.path=='static/assets/silhouette.png'
    configure(monkeypatch,error=httpx.ConnectError('offline'))
    assert asyncio.run(main.manager_avatar('123456789')).path=='static/assets/silhouette.png'


def test_only_registered_manager_ids_and_demo_fallback(monkeypatch):
    calls=configure(monkeypatch,{'user':{'id':'123456789','avatar':'f'*32}})
    for uid in ('999','invalid','123456789012345678901'):
        with pytest.raises(main.HTTPException) as exc:asyncio.run(main.manager_avatar(uid))
        assert exc.value.status_code==404
    monkeypatch.setattr(main,'DEMO',True)
    assert asyncio.run(main.manager_avatar('123456789')).path=='static/assets/silhouette.png'
    assert not calls
