"""Web API and real-time event server. Run exactly one web worker."""
import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, parse_qs

import httpx
from sqlalchemy.exc import SQLAlchemyError
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.websockets import WebSocketState
from itsdangerous import URLSafeTimedSerializer, BadSignature

from app import domain as d, simulation as sim, store
from app.rooms import RoomError, RoomNotFound, RoomUnauthorized
from app import player_pools, room_rules
from app.catalog import CATALOG, public_player, logo, face_url
from app.formations import FORMATIONS
from app.report_recovery import recover_report

DEMO = os.getenv('DEMO_MODE', '').lower() == 'true'
SECRET = os.getenv('SESSION_SECRET', '')
if not SECRET and not DEMO:
    raise RuntimeError('Set SESSION_SECRET to a long random value; DEMO_MODE=true is only for local testing.')
if os.getenv('ENVIRONMENT') == 'production':
    if DEMO: raise RuntimeError('DEMO_MODE must never be enabled in production.')
    if store.URL.startswith('sqlite'): raise RuntimeError('Production requires a durable PostgreSQL DATABASE_URL, not local SQLite.')
    if len(SECRET) < 32 or SECRET.startswith('replace-'): raise RuntimeError('Production SESSION_SECRET must be a long random value.')
    if os.getenv('INTERNAL_SECRET') and len(os.getenv('INTERNAL_SECRET','')) < 32: raise RuntimeError('Production INTERNAL_SECRET must be a long random value.')
    if os.getenv('COOKIE_SECURE','true').lower() != 'true': raise RuntimeError('Production requires secure cookies.')
SECRET = SECRET or 'local-demo-only-not-a-production-secret'
ADMIN_IDS = {x.strip() for x in os.getenv('ADMIN_IDS','').split(',') if x.strip()}
GUILD_ID = os.getenv('DISCORD_GUILD_ID','')
BOT_TOKEN = os.getenv('DISCORD_TOKEN','')
INTERNAL_SECRET = os.getenv('INTERNAL_SECRET','')
CLIENT_ID = os.getenv('DISCORD_CLIENT_ID','')
CLIENT_SECRET = os.getenv('DISCORD_CLIENT_SECRET','')
REDIRECT_URI = os.getenv('DISCORD_REDIRECT_URI','')
connections: set[WebSocket] = set()
socket_rooms = {}
room_scheduler_tasks = {}
# Ephemeral and process-local; the app deliberately runs a single web worker.
presence_sockets: dict[WebSocket, str] = {}
presence_capable: set[WebSocket] = set()
presence_verified_at: dict[WebSocket, float] = {}
presence_lock = asyncio.Lock()
PRESENCE_TIMEOUT = 75
PRESENCE_SIGNER = URLSafeTimedSerializer(SECRET, salt='auction-presence-v1')
quick_sim_tasks: set[asyncio.Task] = set()
membership_cache: dict[str,float] = {}
storage_failed_at = None  # Legacy event compatibility.
storage_failures = {}

def storage_failure():
    return storage_failures.get(store.room_context.get()) if store.room_context.get() else storage_failed_at
def set_storage_failure(value):
    global storage_failed_at
    key=store.room_context.get()
    if key is None:
        storage_failed_at=value
        return
    if value is None: storage_failures.pop(key, None)
    else: storage_failures[key]=value

def scoped_connections():
    return {ws for ws in connections if socket_rooms.get(ws) == store.room_context.get()}


def public_match(match):
    if not match: return match
    result = dict(match)
    if result['status'] != 'finished': result.pop('tactics',None)
    result.pop('spatial_private',None)
    result.pop('spatial_last_pass',None)
    result.pop('spatial_shot_assist',None)
    if result['status'] != 'finished':
        # Only actual participants have provisional ratings; the current score
        # and event counters can still change before the final whistle.
        if isinstance(match.get('performance'),dict):result['live_ratings']=sim.player_ratings(match)
        result['live_incidents']=[e for e in match.get('events',[]) if e.get('type') in ('goal','shot','save','catch','yellow_card','red_card','substitution')]
        result.pop('performance',None)
    result.pop('_substitution_notice',None)
    result.pop('_match_transition',None)
    result.pop('_shootout_private',None)
    result['events'] = result.get('events', [])[-20:]
    # Indicate a pending change without exposing an opponent's planned XI.
    result['pending'] = {uid: True for uid in result.get('pending', {})}
    return result

def snapshot(s):
    result = {k: v for k,v in s.items() if k not in ('bid_receipts','audit','trades','match_history')}
    result['match'] = public_match(s['match'])
    result['standings'] = d.standings(s)
    result['group_tables'] = {g:d.standings(s,g) for g in sorted({f['group'] for f in s['fixtures'] if f.get('group')})}
    result['server_time'] = time.time()
    # Watchlists and internal details are not public.
    locked = bool(s.get('match') and s['match']['status'] != 'finished')
    result['managers'] = {k: {key: value for key,value in m.items() if key != 'watchlist' and not (locked and key == 'tactics' and (not s['match'].get('home') or k in (s['match'].get('home'), s['match'].get('away'))))} for k,m in s['managers'].items()}
    return result

async def presence_payloads():
    targets=scoped_connections()
    online=sorted({uid for ws,uid in presence_sockets.items() if ws in targets})
    compact={'type':'presence','online':online}
    legacy=None
    if targets - presence_capable:
        try:
            # An older open tab treats unknown message types as full snapshots.
            # Include a valid snapshot until the client advertises presence-v1.
            legacy=snapshot(store.read());legacy.update(compact)
        except SQLAlchemyError: pass
    return compact,legacy

async def broadcast_presence():
    # Only registered, verified manager IDs are exposed; anonymous sockets are
    # neither identified nor counted. Multiple sockets for one manager collapse.
    async with presence_lock:
        while scoped_connections():
            compact,legacy=await presence_payloads()
            failed=[]
            async def send(ws):
                payload=compact if ws in presence_capable else legacy
                if payload is None: return
                try: await asyncio.wait_for(ws.send_json(payload), timeout=2)
                except Exception: failed.append(ws)
            await asyncio.gather(*(send(ws) for ws in list(scoped_connections())))
            changed=False
            for ws in failed:
                connections.discard(ws);socket_rooms.pop(ws,None);presence_capable.discard(ws);presence_verified_at.pop(ws,None)
                changed = presence_sockets.pop(ws, None) is not None or changed
            if not changed: break


async def refresh_presence(ws, ticket):
    previous=presence_sockets.get(ws)
    uid=None
    try:
        payload=PRESENCE_SIGNER.loads(ticket, max_age=60)
        if store.room_context.get():
            if payload.get('room') != store.room_context.get(): raise ValueError('Wrong room')
            candidate=str(payload.get('uid',''))
        else:
            user=await current_user(ws)
            candidate=str(user['id'])
        if (payload.get('uid')==candidate and payload.get('csrf')==ws.session.get('csrf')
                and candidate in store.read().get('managers',{})):
            uid=candidate
    except (BadSignature, HTTPException, httpx.HTTPError, SQLAlchemyError, KeyError, TypeError, AttributeError, ValueError):
        pass
    if ws not in connections: return
    if uid:
        presence_sockets[ws]=uid;presence_verified_at[ws]=time.monotonic()
    else:
        presence_sockets.pop(ws,None);presence_verified_at.pop(ws,None)
    if previous!=uid: await broadcast_presence()

async def revoke_presence_session(csrf):
    if not csrf: return
    affected=[ws for ws in scoped_connections() if ws.session.get('csrf')==csrf]
    changed=False
    for ws in affected:
        changed=presence_sockets.pop(ws,None) is not None or changed
        connections.discard(ws);socket_rooms.pop(ws,None);presence_capable.discard(ws);presence_verified_at.pop(ws,None)
        try: await ws.close(code=4001)
        except Exception: pass
    if changed: await broadcast_presence()

async def broadcast(match_only=False):
    if not scoped_connections(): return
    try:
        raw = store.read()
        if match_only and raw['match'] and raw['match']['status'] != 'finished':
            state = {'type':'match_patch','version':raw['version'],'match':public_match(raw['match']),'server_time':time.time()}
        else:
            state = snapshot(raw)
    except SQLAlchemyError as exc:
        print('Broadcast snapshot unavailable:', exc, flush=True)
        return
    failed=[]
    async def send(ws):
        try: await asyncio.wait_for(ws.send_json(state), timeout=2)
        except Exception: failed.append(ws)
    await asyncio.gather(*(send(ws) for ws in list(scoped_connections())))
    changed=False
    for ws in failed:
        connections.discard(ws);socket_rooms.pop(ws,None);presence_capable.discard(ws);presence_verified_at.pop(ws,None)
        changed=presence_sockets.pop(ws,None) is not None or changed
    if changed: await broadcast_presence()

async def scheduler():
    while True:
        await asyncio.sleep(1)
        try:
            state = store.read()
            if storage_failure() is not None:
                with store.transaction() as recovered:
                    lot = recovered['lot']; match = recovered['match']
                    if lot and lot['status'] == 'live':
                        if lot['deadline'] <= storage_failure(): d.settle(recovered)
                        else:
                            lot['remaining'] = lot['deadline'] - storage_failure(); lot['deadline'] = None; lot['status'] = 'paused'
                            d.note(recovered, 'Auction paused after a storage interruption. Organizer can resume.', 'pause')
                    if recovered.get('next_at'):
                        recovered['queue_remaining'] = max(0, recovered['next_at'] - storage_failure()); recovered['next_at'] = None; recovered['queue_paused'] = True
                        d.note(recovered, 'Queued auction paused after a storage interruption.', 'pause')
                    if match and match['status'] == 'live':
                        match['status'] = 'paused'
                        if match.get('quick_sim',{}).get('status')=='running':match['quick_sim']['status']='interrupted'
                        d.note(recovered, 'Match paused after a storage interruption.', 'pause')
                set_storage_failure(None)
                await broadcast(); continue
            lot = state['lot']; match = state['match']; t = time.time()
            expire = lot and lot['status'] == 'live' and lot['deadline'] <= t
            advance = bool(state.get('next_at') and state['next_at'] <= t and not state.get('queue_paused'))
            playing = match and match['status'] == 'live' and match.get('quick_sim',{}).get('status') != 'running' and t - match['last_tick'] >= 1
            if not expire and not playing and not advance: continue
            def advance_tick():
                with store.transaction() as s:
                    lot = s['lot']; match = s['match']; t = time.time()
                    if lot and lot['status'] == 'live' and lot['deadline'] <= t: d.settle(s)
                    if advance: d.advance_queue(s)
                    if match and match['status'] == 'live' and match.get('quick_sim',{}).get('status') != 'running':
                        # Clamp elapsed time after stalls; avoid silently simulating an entire match on restart.
                        elapsed = min(2.5, max(0, t-match['last_tick'])) * match['speed'] + match.get('elapsed', 0)
                        if match.get('engine_version') in ('spatial-1','spatial-2','spatial-3','spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):
                            from app import spatial
                            match['elapsed']=0; match['last_tick']=t
                            spatial.advance(s,elapsed)
                        else:
                            steps = min(int(elapsed / 2), 10)
                            match['elapsed'] = elapsed - steps*2; match['last_tick'] = t
                            for _ in range(steps):
                                if not sim.step(s): break
            await asyncio.to_thread(advance_tick)
            await broadcast(match_only=bool(playing and not expire and not advance))
        except asyncio.CancelledError: raise
        except Exception as exc:
            if storage_failure() is None: set_storage_failure(time.time())
            print('Scheduler failed; authoritative state was not committed:', exc, flush=True)

def recover_scope():
    # A restart must not silently fast-forward a live match.
    state = store.read()
    if (state.get('match') and state['match']['status'] == 'live') or (state.get('lot') and state['lot']['status'] == 'live') or state.get('next_at'):
        with store.transaction() as s:
            if s.get('match') and s['match']['status'] == 'live':
                s['match']['status'] = 'paused'
                if s['match'].get('quick_sim',{}).get('status')=='running':s['match']['quick_sim']['status']='interrupted'
                d.note(s, 'Match paused after server restart. Organizer can resume.', 'pause')
            if s.get('lot') and s['lot']['status'] == 'live':
                lot=s['lot']; lot['remaining']=max(0,lot['deadline']-time.time()); lot['deadline']=None; lot['status']='paused'
                d.note(s, 'Auction paused after server restart. Organizer can resume.', 'pause')
            if s.get('next_at'):
                s['queue_remaining']=max(0,s['next_at']-time.time()); s['next_at']=None; s['queue_paused']=True
                d.note(s, 'Queued auction paused after server restart. Organizer can resume.', 'pause')
    # Reconcile a completed older knockout round after an upgrade/restart.
    # Recheck under the write lock so concurrent calls cannot create duplicates.
    if d.knockout_advance_plan(store.read()):
        with store.transaction() as s:
            d.auto_advance_knockout(s)


def launch_room_scheduler(code):
    if code not in room_scheduler_tasks or room_scheduler_tasks[code].done():
        token=store.room_context.set(code)
        try: room_scheduler_tasks[code]=asyncio.create_task(scheduler())
        finally: store.room_context.reset(token)


@asynccontextmanager
async def lifespan(app):
    global presence_lock
    presence_lock = asyncio.Lock()
    store.setup()
    store.room_store().setup()
    recover_scope()
    for code in store.room_store().codes():
        token=store.room_context.set(code)
        try:
            recover_scope()
            launch_room_scheduler(code)
        finally:
            store.room_context.reset(token)
    task = asyncio.create_task(scheduler())
    yield
    task.cancel()
    for room_task in list(room_scheduler_tasks.values()): room_task.cancel()
    await asyncio.gather(*list(room_scheduler_tasks.values()), return_exceptions=True)
    room_scheduler_tasks.clear()
    for quick_task in list(quick_sim_tasks):quick_task.cancel()
    await asyncio.gather(*list(quick_sim_tasks),return_exceptions=True)
    try: await task
    except asyncio.CancelledError: pass

app = FastAPI(lifespan=lifespan)
class RoomScopeMiddleware:
    def __init__(self, app): self.app=app
    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope,receive,send)
        path=scope.get('path','')
        headers=dict(scope.get('headers',[]))
        code = (headers.get(b'x-room-code',b'').decode('ascii','ignore') if path.startswith('/api/') else '')
        if scope['type']=='websocket' and path=='/ws':
            code=parse_qs(scope.get('query_string',b'').decode('ascii','ignore')).get('room',[''])[0]
        if code and not re.fullmatch(r'[0-9a-f]{20}',code):
            if scope['type']=='websocket':
                return await send({'type':'websocket.close','code':1008})
            return await JSONResponse({'error':'Invalid room code.'},status_code=400)(scope,receive,send)
        token=store.room_context.set(code or None)
        try: await self.app(scope,receive,send)
        finally: store.room_context.reset(token)

app.add_middleware(RoomScopeMiddleware)
app.add_middleware(SessionMiddleware, secret_key=SECRET, https_only=os.getenv('COOKIE_SECURE','true').lower() == 'true', same_site='lax', max_age=86400)
app.mount('/assets', StaticFiles(directory='static/assets'), name='assets')
class RevalidatedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Bare legacy URLs must revalidate too, so old HTML cannot hold onto
        # a stale CSS/JS file indefinitely after a deployment.
        response.headers['Cache-Control'] = 'no-cache'
        return response

app.mount('/static', RevalidatedStaticFiles(directory='static'), name='static')

@app.exception_handler(d.RuleError)
async def rules_error(request, exc): return JSONResponse({'error':str(exc)}, status_code=400)

@app.exception_handler(RoomError)
async def room_error(request, exc):
    status=404 if isinstance(exc,RoomNotFound) else 403 if isinstance(exc,RoomUnauthorized) else 400
    return JSONResponse({'error':str(exc)},status_code=status)

@app.get('/')
async def index():
    # Fingerprint each file from its actual bytes: an old cached stylesheet or
    # script cannot be reused with new HTML after an update. HTML itself must
    # not be cached, so each visit receives the current fingerprints.
    static_dir = Path(__file__).resolve().parent.parent / 'static'
    html = (static_dir / 'index.html').read_text(encoding='utf-8')
    for name in ('style.css', 'dot-field.js', 'rework.js', 'app.js'):
        token = '__ASSET_' + name.replace('.', '_').replace('-', '_').upper() + '__'
        version = hashlib.sha256((static_dir / name).read_bytes()).hexdigest()[:16]
        html = html.replace(token, version)
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})

@app.get('/notification-worker.js')
async def notification_worker():
    # Root scope lets notification clicks focus any page. No offline caching or push.
    path=Path(__file__).resolve().parent.parent / 'static' / 'notification-worker.js'
    return FileResponse(path, media_type='application/javascript', headers={'Cache-Control':'no-cache', 'Service-Worker-Allowed':'/'})



@app.get('/api/rooms/bootstrap')
async def room_bootstrap(request: Request):
    request.session.setdefault('csrf', secrets.token_urlsafe(24))
    return {'csrf':request.session['csrf']}

@app.post('/api/rooms')
async def create_room(request: Request):
    verify_csrf(request)
    try: data=await request.json()
    except Exception: raise HTTPException(400, 'Invalid JSON.')
    if not isinstance(data,dict): raise HTTPException(400, 'Invalid request.')
    room=store.room_store().create(data.get('name'))
    launch_room_scheduler(room['code'])
    return JSONResponse(room, headers={'Cache-Control':'no-store'})

@app.post('/api/rooms/{code}/join')
async def join_room(code: str, request: Request):
    verify_csrf(request)
    try: data=await request.json()
    except Exception: raise HTTPException(400, 'Invalid JSON.')
    if not isinstance(data,dict): raise HTTPException(400, 'Invalid request.')
    room=store.room_store().join(code,data.get('name'))
    token=store.room_context.set(code)
    try: await broadcast()
    finally: store.room_context.reset(token)
    return JSONResponse(room, headers={'Cache-Control':'no-store'})

@app.get('/api/room/pools')
async def room_pools(request: Request):
    if not store.room_context.get(): raise HTTPException(404)
    await current_user(request)
    s=store.read()
    return {'countries':player_pools.available_countries(), 'historical_leagues':list(player_pools.LEAGUE_CLUBS), 'league_squads':list(player_pools.SQUAD_PLAYERS), 'selection':s['room_pool'],
            'coverage':player_pools.squad_coverage(s['room_pool']),
            'readiness':player_pools.readiness(s['room_pool'],len(s['managers']))}

@app.post('/api/room/pool')
async def select_room_pool(request: Request):
    verify_csrf(request)
    user=await current_user(request)
    if not store.room_context.get() or not is_organizer(user): raise HTTPException(403,'Organizer access required.')
    try: selection=await request.json()
    except Exception: raise HTTPException(400,'Invalid JSON.')
    try: player_pools.pool_players(selection)
    except player_pools.PoolError as exc: raise HTTPException(400,str(exc))
    with store.transaction() as s:
        d.need(not s['lot'] and not s['sold'] and not s['unsold'] and not s['queue'] and not s.get('fixtures'), 'Pool cannot change after auction activity or fixtures.')
        s['room_pool']=selection
        d.note(s, 'Organizer selected the '+(selection.get('country') or selection.get('league') or ('UCL 2026/27 selection' if selection.get('kind') == 'ucl' else 'all-time'))+' player pool.')
    await broadcast()
    return {'ok':True}

@app.get('/api/state')
async def state(): return snapshot(store.read())

@app.get('/api/activity')
async def activity():
    # Same public activity as /api/state without recomputing standings for every bot poll.
    return store.read().get('activity',[])

@app.get('/api/me')
async def me(request: Request):
    if store.room_context.get():
        request.session.setdefault('csrf', secrets.token_urlsafe(24))
        try:
            user=await current_user(request)
        except (HTTPException,RoomUnauthorized): user=None
        return {'user':user, 'is_admin':bool(user and user.get('is_owner')), 'csrf':request.session['csrf'], 'demo':False, 'room':store.room_context.get()}
    user = request.session.get('user')
    if user:
        request.session.setdefault('csrf', secrets.token_urlsafe(24))
    return {'user':user, 'is_admin': bool(user and str(user['id']) in ADMIN_IDS), 'csrf':request.session.get('csrf'), 'demo':DEMO}

@app.get('/api/presence/heartbeat')
async def presence_heartbeat(request: Request):
    # Each short-lived ticket comes from the current signed browser session,
    # not from a manager ID supplied by a WebSocket client.
    user=request.session.get('user')
    if store.room_context.get():
        try: user=await current_user(request)
        except (HTTPException,RoomUnauthorized): user=None
    uid=str(user['id']) if user else None
    csrf=request.session.get('csrf')
    ticket=None
    if user and csrf:
        try:
            await current_user(request)
            if uid in store.read().get('managers',{}):
                ticket=PRESENCE_SIGNER.dumps({'uid':uid,'csrf':csrf,'room':store.room_context.get()})
        except (HTTPException,httpx.HTTPError,SQLAlchemyError): pass
    return JSONResponse({'user_id':uid,'csrf':csrf,'ticket':ticket},headers={'Cache-Control':'no-store'})

@app.get('/auth/login')
async def login(request: Request):
    if not CLIENT_ID or not CLIENT_SECRET or not REDIRECT_URI or not GUILD_ID: raise HTTPException(503,'Discord login is not configured.')
    state = secrets.token_urlsafe(24); request.session['oauth_state'] = state
    query = urlencode({'client_id':CLIENT_ID,'redirect_uri':REDIRECT_URI,'response_type':'code','scope':'identify guilds','state':state})
    return RedirectResponse('https://discord.com/oauth2/authorize?' + query)

@app.get('/auth/callback')
async def callback(request: Request, code: str = '', state: str = ''):
    expected = request.session.pop('oauth_state', '')
    if not expected or not secrets.compare_digest(expected,state): raise HTTPException(400,'Invalid OAuth state.')
    async with httpx.AsyncClient(timeout=10) as client:
        token = await client.post('https://discord.com/api/oauth2/token', data={'client_id':CLIENT_ID,'client_secret':CLIENT_SECRET,'grant_type':'authorization_code','code':code,'redirect_uri':REDIRECT_URI}, headers={'Content-Type':'application/x-www-form-urlencoded'})
        if token.status_code != 200: raise HTTPException(400,'Discord login failed.')
        headers={'Authorization':'Bearer '+token.json()['access_token']}
        u=await client.get('https://discord.com/api/users/@me',headers=headers)
        guilds=await client.get('https://discord.com/api/users/@me/guilds',headers=headers)
        if u.status_code != 200 or guilds.status_code != 200 or not any(g['id']==GUILD_ID for g in guilds.json()): raise HTTPException(403,'Join the event Discord server before logging in.')
        user=u.json(); membership_cache[user['id']]=time.time()+300; await revoke_presence_session(request.session.get('csrf')); request.session.clear(); request.session['user']={'id':user['id'],'name':user.get('global_name') or user['username']}; request.session['csrf']=secrets.token_urlsafe(24)
    return RedirectResponse('/?legacy=1')

@app.post('/auth/logout')
async def logout(request: Request):
    verify_csrf(request); await revoke_presence_session(request.session.get('csrf')); request.session.clear(); return {'ok':True}

@app.post('/auth/demo/{uid}')
async def demo_login(uid: str, request: Request):
    if not DEMO: raise HTTPException(404)
    if not uid.isalnum() or len(uid)>30: raise HTTPException(400)
    await revoke_presence_session(request.session.get('csrf')); request.session.clear(); request.session['user']={'id':uid,'name':'Demo '+uid}; request.session['csrf']=secrets.token_urlsafe(24)
    return {'ok':True}


def verify_csrf(request):
    expected=request.session.get('csrf',''); supplied=request.headers.get('x-csrf-token','')
    if not expected or not secrets.compare_digest(expected,supplied): raise HTTPException(403,'Invalid request token. Refresh and try again.')

async def verify_guild_member(uid):
    """Check current guild membership for both website sessions and the bot bridge."""
    uid=str(uid)
    if not uid.isdigit() or len(uid)>20: raise HTTPException(400,'Invalid Discord user ID.')
    if DEMO or membership_cache.get(uid,0) >= time.time(): return
    if not BOT_TOKEN or not GUILD_ID.isdigit(): raise HTTPException(503,'Guild membership verification is not configured.')
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            res=await client.get(f'https://discord.com/api/v10/guilds/{GUILD_ID}/members/{uid}',headers={'Authorization':'Bot '+BOT_TOKEN})
    except httpx.HTTPError:
        raise HTTPException(503,'Discord membership verification is temporarily unavailable.')
    if res.status_code == 404: raise HTTPException(403,'Join the event Discord server first.')
    if res.status_code != 200: raise HTTPException(503,'Discord membership verification is temporarily unavailable.')
    membership_cache[uid]=time.time()+300

async def current_user(request):
    code=store.room_context.get()
    if code:
        credential=request.headers.get('x-room-token','')
        state, identity=store.room_store().read(code,credential)
        m=state['managers'].get(identity['member_id'])
        if not m: raise HTTPException(401,'Room membership required.')
        return {'id':identity['member_id'], 'name':m['name'], 'is_owner':identity['is_owner']}
    user=request.session.get('user')
    if not user: raise HTTPException(401,'Log in with Discord first.')
    # Local demo identities can be alphanumeric; real Discord IDs are numeric.
    if not DEMO: await verify_guild_member(user['id'])
    return user

@app.get('/api/faces/{pid}')
async def player_face(pid: str):
    if pid not in CATALOG: raise HTTPException(404, 'Player not found.')
    url = face_url(pid)
    if url:
        return RedirectResponse(url, status_code=307, headers={'Cache-Control':'public, max-age=300'})
    return FileResponse('static/assets/silhouette.png', media_type='image/png', headers={'Cache-Control':'public, max-age=60'})

# Resolve registered managers through the configured Discord guild only. The
# bot token never leaves the server; cache successful URLs to avoid a lookup on
# every report. A missing image/configuration always gets the local fallback.
manager_avatar_cache = {}

@app.get('/api/managers/{uid}/avatar')
async def manager_avatar(uid: str):
    if not uid.isdigit() or len(uid)>20 or uid not in store.read().get('managers',{}):
        raise HTTPException(404, 'Manager not found.')
    if DEMO or not BOT_TOKEN or not GUILD_ID or not GUILD_ID.isdigit():
        return FileResponse('static/assets/silhouette.png', media_type='image/png', headers={'Cache-Control':'public, max-age=60'})
    cached=manager_avatar_cache.get(uid)
    if cached and cached[0]>time.time():
        if cached[1]:return RedirectResponse(cached[1],status_code=307,headers={'Cache-Control':'public, max-age=300'})
        return FileResponse('static/assets/silhouette.png', media_type='image/png', headers={'Cache-Control':'public, max-age=60'})
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response=await client.get(f'https://discord.com/api/v10/guilds/{GUILD_ID}/members/{uid}',headers={'Authorization':'Bot '+BOT_TOKEN})
        data=response.json() if response.status_code==200 else {}
        if not isinstance(data,dict): raise ValueError('Invalid Discord member')
        user=data.get('user') or {}
        if not isinstance(user,dict): raise ValueError('Invalid Discord user')
        if str(user.get('id'))!=uid: raise ValueError('Discord user does not match manager')
        guild_hash=data.get('avatar');user_hash=user.get('avatar')
        valid=lambda value:isinstance(value,str) and re.fullmatch(r'(?:a_)?[0-9a-f]{32}',value)
        if valid(guild_hash):url=f'https://cdn.discordapp.com/guilds/{GUILD_ID}/users/{uid}/avatars/{guild_hash}.png?size=128'
        elif valid(user_hash):url=f'https://cdn.discordapp.com/avatars/{uid}/{user_hash}.png?size=128'
        elif guild_hash is None and user_hash is None:
            discriminator=str(user.get('discriminator') or '0')
            index=int(discriminator)%5 if discriminator.isdigit() and discriminator!='0' else (int(uid)>>22)%6
            url=f'https://cdn.discordapp.com/embed/avatars/{index}.png'
        else: url=None
        if url:
            manager_avatar_cache[uid]=(time.time()+3600,url)
            return RedirectResponse(url,status_code=307,headers={'Cache-Control':'public, max-age=300'})
    except (httpx.HTTPError, ValueError, TypeError):
        pass
    manager_avatar_cache[uid]=(time.time()+60,None)
    return FileResponse('static/assets/silhouette.png', media_type='image/png', headers={'Cache-Control':'public, max-age=60'})

def room_public_player(pid, selection):
    result = public_player(pid)
    if result:
        result['roster_club'] = player_pools.roster_club(selection, pid)
    return result

@app.get('/api/players')
async def players(q: str = '', era: str = '', position: str = '', nation: str = '', status: str = '', min_ovr: int = 0, max_age: int = 0, club: str = '', offset: int = 0, limit: int = 30):
    q=q.strip().casefold(); club=club.strip().casefold(); offset=max(0,offset); limit=min(60,max(1,limit))
    positions={'GK':{'GK'},'DEF':{'CB','LB','RB','LWB','RWB'},'MID':{'CM','CDM','CAM','DM','AM','LM','RM'},'FWD':{'ST','CF','SS','LW','RW','LWF','RWF'}}
    position=position.upper(); groups=positions.get(position,{position}) if position and position!='ALL' else None
    if status not in ('','available','sold','skipped'): raise HTTPException(400,'Unknown player status.')
    event=store.read();sold={x['player_id'] for x in event['sold']};skipped=set(event['unsold'])-sold
    def matches(p):
        pid=p['id']; name=str(p.get('name') or '').casefold(); pc=str(player_pools.roster_club(event.get('room_pool'), pid) or p.get('club') or '').casefold()
        if event.get('room_pool') and not player_pools.contains(event,pid): return False
        if q and q not in name and q not in pc: return False
        if club and club not in pc: return False
        if era and p['era']!=era: return False
        if groups and p.get('position') not in groups: return False
        if nation and p.get('country')!=nation: return False
        if status=='sold' and pid not in sold: return False
        if status=='skipped' and pid not in skipped: return False
        if status=='available' and (pid in sold or pid in skipped): return False
        if int(p.get('ovr') or 0)<min_ovr: return False
        if max_age:
            try:
                if not p.get('age') or int(p['age'])>max_age:return False
            except (ValueError, TypeError):return False
        return True
    items=[p for p in CATALOG.values() if matches(p)]
    items.sort(key=lambda p: (-int(p.get('ovr') or 0),p['name']))
    return {'total':len(items),'players':[room_public_player(p['id'],event.get('room_pool')) for p in items[offset:offset+limit]],'nations':sorted({p.get('country') for p in CATALOG.values() if p.get('country')})}

@app.get('/api/players/batch')
async def player_batch(ids: str = ''):
    requested = ids.split(',') if ids else []
    if len(requested)>100: raise HTTPException(400,'At most 100 players per request.')
    fields=('id','name','position','club','country','ovr','face','face_fallback','era','club_logo','roster_club')
    selection=store.read().get('room_pool')
    return [{k:p.get(k) for k in fields} for pid in requested if (p:=room_public_player(pid,selection))]

@app.get('/api/players/{pid}')
async def player(pid: str):
    p=room_public_player(pid,store.read().get('room_pool'))
    if not p: raise HTTPException(404,'Player not found.')
    return p

def recorded_contributions(match, uid, pid, row):
    """Return observed goal contributions and whether each match count is complete.

    Current performance rows are sparse counters, so missing keys are zero. Older
    records are not assumed to have complete assist tracking. Their goal events
    can nevertheless establish known contributions without mutating history.
    """
    counters=(row or {}).get('events')
    counters=counters if isinstance(counters,dict) else {}
    def counter(key):
        value=counters.get(key)
        return value if type(value) is int and value>=0 else None
    if match.get('performance_model')==2 and isinstance((row or {}).get('events'),dict):
        return {key:{'value':counter(key) if key in counters else 0,
                     'complete':counter(key) is not None or key not in counters}
                for key in ('goals','assists')}

    events=match.get('events')
    events=events if isinstance(events,list) else []
    goals=[(i,e) for i,e in enumerate(events) if isinstance(e,dict) and e.get('type')=='goal' and e.get('team')==uid]
    score=match.get('score')
    team_score=score[0 if uid==match.get('home') else 1] if isinstance(score,list) and len(score)==2 else None
    score_valid=type(team_score) is int and team_score>=0
    goals_complete=score_valid and len(goals)==team_score and all(e.get('player') for _,e in goals)
    observed_goals=sum(e.get('player')==pid for _,e in goals)
    observed_assists=0;credited=0
    interruptions={'goal','save','catch','pass','block','interception','tackle','ball_recovery','foul','offside',
                   'throw_in','corner','goal_kick','free_kick','penalty','kickoff','halftime',
                   'fulltime','substitution','lineup_change','penalties'}
    for index,event in goals:
        assister=event.get('assist')
        if not assister and event.get('player'):
            # Some older logs attach the recorded assist to the immediately
            # preceding uninterrupted shot, rather than to the goal itself.
            for previous in reversed(events[:index]):
                if not isinstance(previous,dict):break
                if previous.get('type')=='shot':
                    if previous.get('team')==uid and previous.get('player')==event.get('player'):
                        assister=previous.get('assist')
                    break
                if previous.get('type') in interruptions:break
        if assister and assister!=event.get('player'):
            credited+=1
            if assister==pid:observed_assists+=1
    assists_complete=goals_complete and (team_score==0 or credited==team_score)
    result={}
    for key,observed,complete in (('goals',observed_goals,goals_complete),('assists',observed_assists,assists_complete)):
        saved=counter(key)
        # A counter and an event can describe the same goal: never sum them.
        value=max(observed,saved or 0)
        if saved is not None and saved>observed:complete=False
        result[key]={'value':value if complete or value or saved is not None else None,'complete':complete}
    return result


def recorded_appearance(match, uid, pid, row):
    """Derive regulation minutes only from a coherent recorded match timeline.

    Added time is deliberately excluded: the simulator's numeric match clock
    ends at 90 or 120, and its stoppage-time labels do not provide precise durations.
    Older ambiguous timelines remain unknown rather than inventing minutes.
    """
    recovered = recover_report(match)
    starters = recovered.get('starting_lineups', match.get('starting_lineups', {})).get(uid)
    started = (pid in starters) if isinstance(starters, list) else (row.get('starter') if isinstance(row, dict) and isinstance(row.get('starter'), bool) else None)
    result = {'started': started, 'minutes': None}
    events = recovered.get('events')
    final = match.get('lineups', {}).get(uid)
    fulltime = next((e.get('minute') for e in reversed(events) if isinstance(e,dict) and e.get('type')=='fulltime'), None) if isinstance(events,list) else None
    end = 120 if fulltime==120 and match.get('engine_version') in ('spatial-16','spatial-17') else 90
    if (not isinstance(starters, list) or len(starters) != 11 or len(set(starters)) != 11
            or not isinstance(final, list) or len(final) != 11 or not isinstance(events, list)
            or not any(e.get('type') == 'fulltime' and e.get('minute') == end for e in events)):
        return result
    active = set(starters)
    entered = 0 if pid in active else None
    exited = None
    last_minute = 0
    for event in events:
        if event.get('team') != uid or event.get('type') not in ('substitution', 'red_card'):
            continue
        minute = event.get('minute')
        if isinstance(minute, bool) or not isinstance(minute, int) or not last_minute <= minute <= end:
            return result
        last_minute = minute
        if event['type'] == 'substitution':
            incoming, outgoing = event.get('players_in'), event.get('players_out')
            if (not isinstance(incoming, list) or not isinstance(outgoing, list) or not incoming
                    or len(incoming) != len(outgoing) or len(set(incoming + outgoing)) != len(incoming + outgoing)
                    or not set(outgoing) <= active or set(incoming) & active):
                return result
            if pid in outgoing:
                if entered is None or exited is not None: return result
                exited = minute
            if pid in incoming:
                if entered is not None: return result
                entered = minute
            active.difference_update(outgoing)
            active.update(incoming)
        elif event.get('player') == pid:
            if entered is None or exited is not None: return result
            exited = minute
    if active != set(final) or entered is None:
        return result
    result['minutes'] = (exited if exited is not None else end) - entered
    return result


@app.get('/api/players/{pid}/matches')
async def player_match_history(pid: str):
    if not public_player(pid): raise HTTPException(404,'Player not found.')
    state=store.read();history=[];fixtures={f['id']:f for f in state.get('fixtures',[])}
    for match in reversed(state.get('match_history',[])):
        for uid in (match['home'],match['away']):
            row=next((r for r in match.get('ratings',{}).get(uid,[]) if r.get('player')==pid),None)
            appeared=bool(row or pid in match.get('starting_lineups',{}).get(uid,[]) or pid in match.get('lineups',{}).get(uid,[]) or
                          any(e.get('team')==uid and (e.get('player')==pid or e.get('assist')==pid or pid in (e.get('players_in') or []) or pid in (e.get('players_out') or [])) for e in match.get('events',[])))
            if appeared:
                fixture=fixtures.get(match['fixture_id'],{})
                history.append({'fixture_id':match['fixture_id'],'round':fixture.get('round'),'stage':fixture.get('stage'),'home':match['home'],'away':match['away'],
                                'score':match['score'],'team':uid,'rating':row,
                                'performance_model':match.get('performance_model'), 'appearance':recorded_appearance(match,uid,pid,row), 'contributions':recorded_contributions(match,uid,pid,row)})
    return history

@app.get('/api/matches/{fixture_id}')
async def match_report(fixture_id: str):
    s=store.read(); match=next((m for m in s.get('match_history',[]) if m['fixture_id']==fixture_id),None)
    if not match: raise HTTPException(404,'No completed match report.')
    result={k:v for k,v in match.items() if k not in ('spatial_private','spatial_last_pass','spatial_shot_assist')}
    result.update(recover_report(match))
    # Complete historical spatial event logs can reconstruct the team count;
    # leave legacy models without recorded offsides explicitly unavailable.
    if (match.get('engine_version') or '').startswith('spatial-'):
        result['stats']={uid:{**match.get('stats',{}).get(uid,{}), 'offsides':match.get('stats',{}).get(uid,{}).get('offsides',
            sum(e.get('type')=='offside' and e.get('team')==uid for e in match.get('events',[])))} for uid in (match['home'],match['away'])}
    return result

@app.get('/api/scorers')
async def scorers():
    s=store.read(); totals={}
    for match in s.get('match_history',[]):
        for event in match['events']:
            if event['type']=='goal' and event.get('player'):
                key=(event['player'],event['team']); totals[key]=totals.get(key,0)+1
    return [{'player_id':pid,'manager_id':uid,'goals':count} for (pid,uid),count in sorted(totals.items(),key=lambda x:(-x[1],x[0]))]

@app.get('/api/leaderboards')
async def leaderboards():
    """Aggregate only recorded completed-match contributions, per player and team.

    Goal/assist recovery follows the same conservative rules as player history;
    Recorded tackles (including loose-ball challenges) and saves require the
    newer detailed counters. Older matches can contribute known goals/assists
    but may have incomplete records.
    """
    matches=store.read().get('match_history',[])
    totals={key:{} for key in ('goals','assists','tackles','saves')}
    partial={key:False for key in totals}
    for match in matches:
        events=match.get('events') if isinstance(match.get('events'),list) else []
        ratings=match.get('ratings') if isinstance(match.get('ratings'),dict) else {}
        for uid in (match.get('home'),match.get('away')):
            if not uid: continue
            rows={r['player']:r for r in ratings.get(uid,[]) if isinstance(r,dict) and r.get('player')}
            candidates=set(rows)
            for event in events:
                if isinstance(event,dict) and event.get('team')==uid:
                    candidates.update(x for x in (event.get('player'),event.get('assist')) if x)
            score=match.get('score'); index=0 if uid==match.get('home') else 1
            team_score=score[index] if isinstance(score,list) and len(score)==2 else None
            goal_events=[e for e in events if isinstance(e,dict) and e.get('team')==uid and e.get('type')=='goal']
            if type(team_score) is not int or len(goal_events)<team_score or any(not e.get('player') for e in goal_events):
                partial['goals']=partial['assists']=True
            if match.get('performance_model')!=2 or not rows:
                partial['tackles']=partial['saves']=True
                if team_score and not candidates: partial['assists']=True
            for pid in candidates:
                row=rows.get(pid); contribution=recorded_contributions(match,uid,pid,row)
                for key in ('goals','assists'):
                    item=contribution[key]
                    if not item['complete']: partial[key]=True
                    if item['value']:
                        totals[key][(pid,uid)]=totals[key].get((pid,uid),0)+item['value']
                counts=(row or {}).get('events')
                if match.get('performance_model')==2 and isinstance(counts,dict):
                    for key,field in (('tackles','tackles'),('saves','saves')):
                        value=counts.get(field,0)
                        if key=='tackles':
                            # A contradictory/missing total cannot erase known wins.
                            # Treat them as a lower bound, never as a complete total.
                            won=counts.get('tackles_won',0)
                            if type(won) is int and won>0 and (type(value) is not int or value<won):
                                value=won;partial[key]=True
                        if type(value) is int and value>0:
                            totals[key][(pid,uid)]=totals[key].get((pid,uid),0)+value
                        elif type(value) is not int or value<0: partial[key]=True
                elif row:
                    partial['tackles']=partial['saves']=True
    return {'metrics':{key:[{'player_id':pid,'manager_id':uid,'value':count}
                           for (pid,uid),count in sorted(rows.items(),key=lambda x:(-x[1],x[0]))]
                       for key,rows in totals.items()}, 'partial':partial,'matches':len(matches)}

@app.get('/api/tactics-config')
async def tactics_config():
    from app.tactics import config
    return config()

@app.get('/api/formations')
async def formations(): return FORMATIONS

@app.get('/api/logo/{club}')
async def club_logo(club: str): return {'url':logo(club)}


def is_organizer(user):
    return bool(user.get('is_owner')) if store.room_context.get() else str(user['id']) in ADMIN_IDS


def perform(s, action, payload, actor, is_admin):
    uid = str(actor['id'])
    admin_actions={'register','draw','nominate','pause_auction','resume_auction','unsold','undo_sale','create_fixtures','advance','start_match','quick_sim','pause_match','resume_match','speed','trades_enabled','queue_add','queue_remove','queue_next','fill_apply','fill_undo'}
    if action in admin_actions and not is_admin: raise HTTPException(403,'Organizer access required.')
    if s.get('room_pool') and action == 'fill_apply': room_rules.require_auction_participants(s)
    if action in ('start_match','quick_sim','pause_match','resume_match','speed','substitute','match_lineup'):
        d.need(not (s.get('match') and s['match'].get('quick_sim',{}).get('status')=='running'), 'Quick sim is already running; match controls are unavailable.')
    if s.get('room_pool') and action in ('join','register'):
        raise HTTPException(400,'Use the room invitation to join.')
    if action == 'join':
        d.register(s,uid,actor.get('name',''))
    elif action == 'register':
        target=str(payload.get('user_id','')); d.need(target.isdigit() and 1 <= len(target) <= 20, 'Enter a valid Discord user ID.'); d.register(s,target,payload.get('name',''))
    elif action == 'draw':
        if s.get('room_pool'): room_rules.draw_expanded(s, bool(payload.get('all',True)))
        else: d.draw(s, bool(payload.get('all',True)))
    elif action == 'nominate': d.nominate(s,payload.get('player_id'))
    elif action == 'bid': return d.bid(s,uid,payload.get('amount'),payload.get('lot_id'),payload.get('key'))
    elif action == 'pause_auction': d.pause_lot(s)
    elif action == 'resume_auction': d.resume_lot(s)
    elif action == 'unsold':
        if 'expected_lot_id' in payload: d.need(s.get('lot') and s['lot']['id']==payload['expected_lot_id'], 'The current player changed; try again.')
        d.settle(s,True)
    elif action == 'undo_sale': d.undo_sale(s,payload.get('lot_id'))
    elif action == 'lineup': d.save_lineup(s,uid,payload.get('formation'),payload.get('lineup'),payload.get('tactics'))
    elif action == 'watch':
        m=d.manager(s,uid); pid=payload.get('player_id'); d.need(pid in CATALOG,'Player not found.')
        if 'enabled' in payload:
            enabled=payload['enabled'];d.need(type(enabled) is bool, 'Invalid watchlist selection.')
            if enabled and pid not in m['watchlist']:m['watchlist'].append(pid)
            elif not enabled and pid in m['watchlist']:m['watchlist'].remove(pid)
        elif pid in m['watchlist']:m['watchlist'].remove(pid)
        else:m['watchlist'].append(pid)
    elif action == 'create_fixtures': d.league_fixtures(s,payload.get('format'))
    elif action == 'advance': d.advance(s)
    elif action == 'start_match': sim.start(s,payload.get('fixture_id'))
    elif action == 'quick_sim':
        target=payload.get('target','fulltime')
        d.need(target in ('fulltime','goal','halftime'), 'Choose a valid simulation target.')
        if payload.get('fixture_id'):
            sim.start(s,payload['fixture_id'])
        else:
            m=s.get('match');d.need(m and m['status'] in ('live','paused'), 'No active match.')
            d.need(payload.get('match_id')==m['id'], 'The match changed; reopen match centre.')
            if target=='halftime':
                d.need(not any(e.get('type')=='halftime' for e in m['events']) and m.get('clock',{}).get('half',1)==1 and not (m.get('engine_version') in (None,'0.2') and m['minute']>=45), 'Half-time has already passed.')
        m=s['match'];m['status']='live';m['last_tick']=time.time()
        m['quick_sim']={'status':'running','iterations':0,'target':target}
        d.note(s, 'Organizer started quick sim. Pending changes apply at a stoppage if possible.', 'match')
    elif action in ('pause_match','resume_match'):
        m=s.get('match'); d.need(m and m['status'] in ('live','paused'),'No active match.')
        m['status']='paused' if action=='pause_match' else 'live'; m['last_tick']=time.time()
        if action=='resume_match' and m.get('quick_sim',{}).get('status') in ('failed','interrupted','reached'):m.pop('quick_sim',None)
        d.note(s, f"Match {m['status']} by organizer.", 'pause')
    elif action == 'speed':
        m=s.get('match'); speed=payload.get('speed'); d.need(m and m['status'] in ('live','paused'),'No active match.'); d.need(type(speed) is int and speed in (1,2,4),'Choose 1×, 2× or 4×.')
        m['speed']=speed; m['last_tick']=time.time()
    elif action == 'substitute': sim.request_sub(s,uid,payload.get('off'),payload.get('on'))
    elif action == 'match_lineup': sim.request_lineup_change(s,uid,payload.get('lineup'),payload.get('expected'))
    elif action == 'trade_offer': return d.offer_trade(s,uid,str(payload.get('other','')),payload.get('give'),payload.get('receive'))
    elif action == 'trade_accept': d.resolve_trade(s,uid,payload.get('trade_id'),True)
    elif action == 'trade_reject': d.resolve_trade(s,uid,payload.get('trade_id'),False)
    elif action == 'trades_enabled': s['trades_enabled']=bool(payload.get('enabled')); d.note(s, 'Trading enabled.' if s['trades_enabled'] else 'Trading disabled.')
    elif action == 'queue_add':
        pid=payload.get('player_id'); d.need(pid in CATALOG,'Player not found.'); d.need(player_pools.contains(s,pid),'Player is outside the selected auction pool.'); d.need(pid not in s['queue'],'Already in queue.')
        d.need(not any(x['player_id']==pid for x in s['sold']), 'Player has already been sold.')
        d.need(not s.get('lot') or s['lot']['player_id']!=pid or s['lot']['status'] in ('sold','unsold'), 'Player is already in the active lot.')
        s['queue'].append(pid)
        if s.get('lot') and s['lot']['status'] in ('sold','unsold') and not s.get('queue_paused') and not s.get('next_at'): s['next_at']=time.time()+8
    elif action == 'queue_remove':
        pid=payload.get('player_id'); d.need(pid in s['queue'],'Player is not in the queue.'); s['queue'].remove(pid)
        if not s['queue'] and not s['settings'].get('auto_pool', True): s['next_at']=None; s['queue_paused']=False; s['queue_remaining']=None
    elif action == 'queue_next':
        d.need(s['queue'],'Queue is empty.'); d.nominate(s,s['queue'][0])
    elif action == 'fill_apply':
        result=d.fill_apply(s,payload.get('version')); s['audit'].append({'at':time.time(),'actor':uid,'action':action,'payload':payload}); return result
    elif action == 'fill_undo': d.fill_undo(s,payload.get('fill_id'))
    else: raise HTTPException(404,'Unknown action.')
    if action in admin_actions:
        s['audit'].append({'at':time.time(),'actor':uid,'action':action,'payload':payload}); s['audit']=s['audit'][-1000:]
    return {'ok':True, **({'match_id':s['match']['id']} if action=='quick_sim' else {})}


@app.get('/api/my-watchlist')
async def my_watchlist(request: Request):
    user=await current_user(request)
    m=d.manager(store.read(),str(user['id']))
    return JSONResponse(m['watchlist'], headers={'Cache-Control':'no-store','X-Watchlist-Owner':str(user['id'])})


@app.get('/api/my-trades')
async def my_trades(request: Request):
    user=await current_user(request); uid=str(user['id']); s=store.read()
    return [t for t in s['trades'] if uid in (t['from'],t['to'])]

@app.get('/api/admin/export')
async def export_event(request: Request):
    user=await current_user(request)
    if not is_organizer(user): raise HTTPException(403,'Organizer access required.')
    return JSONResponse(store.read(),headers={'Cache-Control':'no-store','Content-Disposition':'attachment; filename="auction-event.json"'})

@app.get('/api/admin/fill-preview')
async def fill_preview(request: Request):
    user=await current_user(request)
    if not is_organizer(user): raise HTTPException(403,'Organizer access required.')
    s=store.read()
    if s.get('room_pool'): room_rules.require_auction_participants(s)
    return {'version':s['version'], 'plan':d.fill_plan(s)}

def quick_sim_batch(match_id):
    """Run bounded normal engine advances in an atomic stored batch."""
    from app import spatial
    with store.transaction() as s:
        m=s.get('match')
        if not m or m.get('id')!=match_id or m.get('status')!='live' or m.get('quick_sim',{}).get('status')!='running':
            return 'stopped'
        job=m['quick_sim']
        for _ in range(8):
            if m['status']!='live':break
            if job['iterations']>=(30000 if m.get('engine_version') in ('spatial-1','spatial-2') and job.get('target','fulltime')!='fulltime' else 2000):
                m['status']='paused';job['status']='failed';d.note(s,'Quick sim reached its safety limit; the match was paused.','pause');return 'failed'
            job['iterations']+=1
            engine=m.get('engine_version');target=job.get('target','fulltime');before=len(m['events'])
            if engine in {f'spatial-{n}' for n in range(1,18)}:
                # Early engines do not break their advance at goal/half-time;
                # use one fixed step so a partial jump cannot run past it.
                seconds=spatial.DT/spatial._timing(m)[0] if engine in ('spatial-1','spatial-2') and target!='fulltime' else 4
                spatial.advance(s,seconds)
            elif engine in (None,'0.2'):
                sim.step(s)
            else:
                raise RuntimeError(f'Unsupported match engine: {engine}')
            if m['status']=='finished':break
            reached=any(e.get('type')==target for e in m['events'][before:])
            if target=='halftime' and engine in (None,'0.2') and m['minute']>=45:reached=True
            if target!='fulltime' and reached:
                m['status']='paused';m['last_tick']=time.time();job['status']='reached'
                d.note(s, f"Quick sim paused at {'the next goal' if target=='goal' else 'half-time'}. Organizer can resume.", 'pause')
                return 'reached'
        if m['status']=='finished':
            job['status']='complete'
            # The saved match history shares this job dict until the transaction serializes.
            return 'finished'
        m['last_tick']=time.time()
        return 'running'


async def run_quick_sim(match_id):
    try:
        while True:
            result=await asyncio.to_thread(quick_sim_batch,match_id)
            if result!='running':
                await broadcast();return
            await asyncio.sleep(.001)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        if isinstance(exc,SQLAlchemyError):set_storage_failure(storage_failure() or time.time())
        print('Quick sim failed; last committed match state is preserved:',exc,flush=True)
        try:
            def pause_failed():
                with store.transaction() as s:
                    m=s.get('match')
                    if m and m.get('id')==match_id and m.get('quick_sim',{}).get('status')=='running':
                        m['status']='paused';m['quick_sim']['status']='failed';d.note(s,'Quick sim failed; the match was paused. Organizer can resume or retry.','pause')
            await asyncio.to_thread(pause_failed)
            await broadcast()
        except Exception as failure:
            if isinstance(failure,SQLAlchemyError):set_storage_failure(storage_failure() or time.time())
            print('Could not save quick sim failure state:',failure,flush=True)


def launch_quick_sim(match_id):
    task=asyncio.create_task(run_quick_sim(match_id))
    quick_sim_tasks.add(task);task.add_done_callback(quick_sim_tasks.discard)


@app.post('/api/action/{action}')
async def action(action: str, request: Request):
    verify_csrf(request); user=await current_user(request)
    try: payload=await request.json()
    except Exception: raise HTTPException(400,'Invalid JSON.')
    if not isinstance(payload,dict): raise HTTPException(400,'Invalid request.')
    if action=='register' and str(user['id']) in ADMIN_IDS: await verify_guild_member(payload.get('user_id',''))
    if action=='trade_offer' and not store.room_context.get(): await verify_guild_member(payload.get('other',''))
    try:
        if storage_failure() is not None: raise HTTPException(503,'Event storage is recovering. Please wait.')
        with store.transaction() as s: result=perform(s,action,payload,user,is_organizer(user))
    except SQLAlchemyError:
        set_storage_failure(storage_failure() or time.time())
        raise HTTPException(503,'Event storage is unavailable; no bid was accepted. Please wait.')
    if action=='quick_sim':launch_quick_sim(result['match_id'])
    await broadcast()
    return result

# The bridge is a trusted server-to-server interface, not a public user API.
# Only the Discord companion's explicitly supported actions are allowed.
BOT_ACTIONS = frozenset({'join','register','draw','nominate','pause_auction','resume_auction',
    'unsold','undo_sale','queue_next','queue_add','queue_remove','create_fixtures','advance','start_match','quick_sim',
    'pause_match','resume_match','speed','trade_offer','trade_accept','trade_reject'})

def require_bot_secret(request):
    token=request.headers.get('x-internal-secret','')
    if not INTERNAL_SECRET or not secrets.compare_digest(INTERNAL_SECRET,token): raise HTTPException(403,'Unauthorized.')

@app.get('/internal/trades/{uid}')
async def internal_trades(uid: str, request: Request):
    require_bot_secret(request)
    await verify_guild_member(uid)
    return [t for t in store.read()['trades'] if uid in (t['from'],t['to']) and t['status']=='pending']

@app.post('/internal/action/{action}')
async def internal_action(action: str, request: Request):
    require_bot_secret(request)
    if action not in BOT_ACTIONS: raise HTTPException(404,'Unsupported bot action.')
    if storage_failure() is not None: raise HTTPException(503,'Event storage is recovering.')
    try: data=await request.json()
    except Exception: raise HTTPException(400,'Invalid JSON.')
    if not isinstance(data,dict): raise HTTPException(400,'Invalid request.')
    actor=data.get('actor',{}); payload=data.get('payload',{})
    if not isinstance(actor,dict) or not str(actor.get('id','')).isdigit() or len(str(actor['id']))>20: raise HTTPException(400,'Invalid actor.')
    if not isinstance(payload,dict): raise HTTPException(400,'Invalid request.')
    if action=='join' and (not isinstance(actor.get('name'),str) or not actor['name'].strip()): raise HTTPException(400,'Invalid manager name.')
    await verify_guild_member(actor['id'])
    if action=='register': await verify_guild_member(payload.get('user_id',''))
    if action=='trade_offer': await verify_guild_member(payload.get('other',''))
    try:
        with store.transaction() as s: result=perform(s,action,payload,actor,str(actor['id']) in ADMIN_IDS)
    except SQLAlchemyError:
        set_storage_failure(storage_failure() or time.time())
        raise HTTPException(503,'Event storage is unavailable. Try again shortly.')
    if action=='quick_sim':launch_quick_sim(result['match_id'])
    await broadcast()
    return result

@app.websocket('/ws')
async def websocket(ws: WebSocket):
    if store.room_context.get():
        try: store.read()
        except RoomNotFound:
            await ws.close(code=1008); return
    await ws.accept(); connections.add(ws); socket_rooms[ws]=store.room_context.get()
    try:
        await ws.send_json(snapshot(store.read()))
        # Send a legacy-compatible initial list before client negotiation.
        async with presence_lock:
            compact,legacy=await presence_payloads()
            if legacy is not None: await ws.send_json(legacy)
        while True:
            remaining=PRESENCE_TIMEOUT
            if ws in presence_sockets:
                remaining=min(remaining,max(.01,presence_verified_at[ws]+PRESENCE_TIMEOUT-time.monotonic()))
            try: message=await asyncio.wait_for(ws.receive_text(),timeout=remaining)
            except asyncio.TimeoutError:
                if ws in presence_sockets and time.monotonic()-presence_verified_at.get(ws,0)>=PRESENCE_TIMEOUT:
                    presence_sockets.pop(ws,None);presence_verified_at.pop(ws,None);await broadcast_presence()
                    continue
                break
            if message=='presence-v1':
                presence_capable.add(ws)
            elif len(message)<=4096 and message.startswith('{'):
                try:
                    payload=json.loads(message)
                    if isinstance(payload,dict) and payload.get('type')=='presence-v1':
                        await refresh_presence(ws,payload.get('ticket'))
                except (ValueError,TypeError): pass
            if ws in presence_sockets and time.monotonic()-presence_verified_at.get(ws,0)>=PRESENCE_TIMEOUT:
                presence_sockets.pop(ws,None);presence_verified_at.pop(ws,None);await broadcast_presence()
    except WebSocketDisconnect: pass
    except RuntimeError:
        # A concurrent logout or failed send can close the ASGI socket before
        # receive_text resumes (Starlette versions differ in the exception).
        if ws.application_state!=WebSocketState.DISCONNECTED and ws.client_state!=WebSocketState.DISCONNECTED: raise
    finally:
        connections.discard(ws);socket_rooms.pop(ws,None);presence_capable.discard(ws);presence_verified_at.pop(ws,None)
        removed=presence_sockets.pop(ws,None)
        if removed is not None: await broadcast_presence()
        try: await ws.close()
        except Exception: pass
