"""Web API and real-time event server. Run exactly one web worker."""
import asyncio
import hashlib
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy.exc import SQLAlchemyError
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import domain as d, simulation as sim, store
from app.catalog import CATALOG, public_player, logo
from app.formations import FORMATIONS

DEMO = os.getenv('DEMO_MODE', '').lower() == 'true'
SECRET = os.getenv('SESSION_SECRET', '')
if not SECRET and not DEMO:
    raise RuntimeError('Set SESSION_SECRET to a long random value; DEMO_MODE=true is only for local testing.')
if os.getenv('ENVIRONMENT') == 'production':
    if DEMO: raise RuntimeError('DEMO_MODE must never be enabled in production.')
    if store.URL.startswith('sqlite'): raise RuntimeError('Production requires a durable PostgreSQL DATABASE_URL, not local SQLite.')
    if len(SECRET) < 32 or SECRET.startswith('replace-'): raise RuntimeError('Production SESSION_SECRET must be a long random value.')
    for key in ('DISCORD_CLIENT_ID','DISCORD_CLIENT_SECRET','DISCORD_REDIRECT_URI','DISCORD_GUILD_ID','DISCORD_TOKEN','ADMIN_IDS','INTERNAL_SECRET'):
        if not os.getenv(key): raise RuntimeError(f'Production requires {key}.')
    if len(os.getenv('INTERNAL_SECRET','')) < 32: raise RuntimeError('Production INTERNAL_SECRET must be a long random value.')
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
membership_cache: dict[str,float] = {}
storage_failed_at = None


def public_match(match):
    if not match: return match
    result = dict(match)
    if result['status'] != 'finished': result.pop('tactics',None)
    result.pop('spatial_private',None)
    result.pop('spatial_last_pass',None)
    result.pop('spatial_shot_assist',None)
    if result['status'] != 'finished':result.pop('performance',None)
    result.pop('_match_transition',None)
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

async def broadcast(match_only=False):
    if not connections: return
    try:
        raw = store.read()
        if match_only and raw['match'] and raw['match']['status'] != 'finished':
            state = {'type':'match_patch','version':raw['version'],'match':public_match(raw['match']),'server_time':time.time()}
        else:
            state = snapshot(raw)
    except SQLAlchemyError as exc:
        print('Broadcast snapshot unavailable:', exc, flush=True)
        return
    async def send(ws):
        try: await asyncio.wait_for(ws.send_json(state), timeout=2)
        except Exception: connections.discard(ws)
    await asyncio.gather(*(send(ws) for ws in list(connections)))

async def scheduler():
    global storage_failed_at
    while True:
        await asyncio.sleep(1)
        try:
            state = store.read()
            if storage_failed_at is not None:
                with store.transaction() as recovered:
                    lot = recovered['lot']; match = recovered['match']
                    if lot and lot['status'] == 'live':
                        if lot['deadline'] <= storage_failed_at: d.settle(recovered)
                        else:
                            lot['remaining'] = lot['deadline'] - storage_failed_at; lot['deadline'] = None; lot['status'] = 'paused'
                            d.note(recovered, 'Auction paused after a storage interruption. Organizer can resume.', 'pause')
                    if recovered.get('next_at'):
                        recovered['queue_remaining'] = max(0, recovered['next_at'] - storage_failed_at); recovered['next_at'] = None; recovered['queue_paused'] = True
                        d.note(recovered, 'Queued auction paused after a storage interruption.', 'pause')
                    if match and match['status'] == 'live':
                        match['status'] = 'paused'; d.note(recovered, 'Match paused after a storage interruption.', 'pause')
                storage_failed_at = None
                await broadcast(); continue
            lot = state['lot']; match = state['match']; t = time.time()
            expire = lot and lot['status'] == 'live' and lot['deadline'] <= t
            advance = bool(state.get('next_at') and state['next_at'] <= t and not state.get('queue_paused'))
            playing = match and match['status'] == 'live' and t - match['last_tick'] >= 1
            if not expire and not playing and not advance: continue
            def advance_tick():
                with store.transaction() as s:
                    lot = s['lot']; match = s['match']; t = time.time()
                    if lot and lot['status'] == 'live' and lot['deadline'] <= t: d.settle(s)
                    if advance: d.advance_queue(s)
                    if match and match['status'] == 'live':
                        # Clamp elapsed time after stalls; avoid silently simulating an entire match on restart.
                        elapsed = min(2.5, max(0, t-match['last_tick'])) * match['speed'] + match.get('elapsed', 0)
                        if match.get('engine_version') in ('spatial-1','spatial-2','spatial-3','spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11'):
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
            if storage_failed_at is None: storage_failed_at = time.time()
            print('Scheduler failed; authoritative state was not committed:', exc, flush=True)

@asynccontextmanager
async def lifespan(app):
    store.setup()
    # A restart must not silently fast-forward a live match.
    state = store.read()
    if (state.get('match') and state['match']['status'] == 'live') or (state.get('lot') and state['lot']['status'] == 'live') or state.get('next_at'):
        with store.transaction() as s:
            if s.get('match') and s['match']['status'] == 'live':
                s['match']['status'] = 'paused'; d.note(s, 'Match paused after server restart. Organizer can resume.', 'pause')
            if s.get('lot') and s['lot']['status'] == 'live':
                lot=s['lot']; lot['remaining']=max(0,lot['deadline']-time.time()); lot['deadline']=None; lot['status']='paused'
                d.note(s, 'Auction paused after server restart. Organizer can resume.', 'pause')
            if s.get('next_at'):
                s['queue_remaining']=max(0,s['next_at']-time.time()); s['next_at']=None; s['queue_paused']=True
                d.note(s, 'Queued auction paused after server restart. Organizer can resume.', 'pause')
    task = asyncio.create_task(scheduler())
    yield
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass

app = FastAPI(lifespan=lifespan)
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

@app.get('/api/state')
async def state(): return snapshot(store.read())

@app.get('/api/me')
async def me(request: Request):
    user = request.session.get('user')
    if user:
        request.session.setdefault('csrf', secrets.token_urlsafe(24))
    return {'user':user, 'is_admin': bool(user and str(user['id']) in ADMIN_IDS), 'csrf':request.session.get('csrf'), 'demo':DEMO}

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
        user=u.json(); membership_cache[user['id']]=time.time()+300; request.session.clear(); request.session['user']={'id':user['id'],'name':user.get('global_name') or user['username']}; request.session['csrf']=secrets.token_urlsafe(24)
    return RedirectResponse('/')

@app.post('/auth/logout')
async def logout(request: Request):
    verify_csrf(request); request.session.clear(); return {'ok':True}

@app.post('/auth/demo/{uid}')
async def demo_login(uid: str, request: Request):
    if not DEMO: raise HTTPException(404)
    if not uid.isalnum() or len(uid)>30: raise HTTPException(400)
    request.session.clear(); request.session['user']={'id':uid,'name':'Demo '+uid}; request.session['csrf']=secrets.token_urlsafe(24)
    return {'ok':True}


def verify_csrf(request):
    expected=request.session.get('csrf',''); supplied=request.headers.get('x-csrf-token','')
    if not expected or not secrets.compare_digest(expected,supplied): raise HTTPException(403,'Invalid request token. Refresh and try again.')

async def current_user(request):
    user=request.session.get('user')
    if not user: raise HTTPException(401,'Log in with Discord first.')
    if not DEMO and membership_cache.get(str(user['id']),0) < time.time():
        if not BOT_TOKEN or not GUILD_ID: raise HTTPException(503,'Guild membership verification is not configured.')
        async with httpx.AsyncClient(timeout=8) as client:
            res=await client.get(f'https://discord.com/api/v10/guilds/{GUILD_ID}/members/{user["id"]}',headers={'Authorization':'Bot '+BOT_TOKEN})
        if res.status_code != 200: raise HTTPException(403,'Could not verify current Discord server membership.')
        membership_cache[str(user['id'])]=time.time()+300
    return user

@app.get('/api/faces/{pid}')
async def player_face(pid: str):
    from app.faces import get_face
    if pid not in CATALOG: raise HTTPException(404, 'Player not found.')
    image = await get_face(pid)
    if image:
        return Response(image, media_type='image/png', headers={'Cache-Control':'public, max-age=86400'})
    return FileResponse('static/assets/silhouette.png', media_type='image/png', headers={'Cache-Control':'public, max-age=60'})

@app.get('/api/players')
async def players(q: str = '', era: str = '', position: str = '', nation: str = '', status: str = '', min_ovr: int = 0, max_age: int = 0, club: str = '', offset: int = 0, limit: int = 30):
    q=q.strip().casefold(); club=club.strip().casefold(); offset=max(0,offset); limit=min(60,max(1,limit))
    positions={'GK':{'GK'},'DEF':{'CB','LB','RB','LWB','RWB'},'MID':{'CM','CDM','CAM','DM','AM','LM','RM'},'FWD':{'ST','CF','SS','LW','RW','LWF','RWF'}}
    position=position.upper(); groups=positions.get(position,{position}) if position and position!='ALL' else None
    if status not in ('','available','sold','skipped'): raise HTTPException(400,'Unknown player status.')
    event=store.read();sold={x['player_id'] for x in event['sold']};skipped=set(event['unsold'])-sold
    def matches(p):
        pid=p['id']; name=str(p.get('name') or '').casefold(); pc=str(p.get('club') or '').casefold()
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
    return {'total':len(items),'players':[public_player(p['id']) for p in items[offset:offset+limit]],'nations':sorted({p.get('country') for p in CATALOG.values() if p.get('country')})}

@app.get('/api/players/batch')
async def player_batch(ids: str = ''):
    requested = ids.split(',') if ids else []
    if len(requested)>100: raise HTTPException(400,'At most 100 players per request.')
    fields=('id','name','position','club','country','ovr','face','era','club_logo')
    return [{k:p.get(k) for k in fields} for pid in requested if (p:=public_player(pid))]

@app.get('/api/players/{pid}')
async def player(pid: str):
    p=public_player(pid)
    if not p: raise HTTPException(404,'Player not found.')
    return p

@app.get('/api/players/{pid}/matches')
async def player_match_history(pid: str):
    if not public_player(pid): raise HTTPException(404,'Player not found.')
    state=store.read();history=[];fixtures={f['id']:f for f in state.get('fixtures',[])}
    for match in reversed(state.get('match_history',[]) or []):
        for uid in (match['home'],match['away']):
            ratings=match.get('ratings') or {};lineups=match.get('lineups') or {};events=match.get('events') or []
            row=next((r for r in ratings.get(uid,[]) or [] if isinstance(r,dict) and r.get('player')==pid),None)
            performance=match.get('performance') if isinstance(match.get('performance'),dict) else {}
            performance_row=performance.get(uid,{}).get(pid) if isinstance(performance.get(uid),dict) else None
            appeared=bool(row or pid in (lineups.get(uid) or []) or performance_row is not None or
                          any(isinstance(e,dict) and e.get('team')==uid and
                              (sim._recorded_event_player(e)==pid or any(e.get(k)==pid for k in ('assist','assist_id','assister')))
                              for e in events))
            if appeared:
                fixture=fixtures.get(match['fixture_id'],{})
                starter=row.get('starter') if isinstance(row,dict) and 'starter' in row else performance_row.get('starter') if isinstance(performance_row,dict) else None
                history.append({'fixture_id':match['fixture_id'],'round':fixture.get('round'),'stage':fixture.get('stage'),'home':match['home'],'away':match['away'],
                                'score':match['score'],'team':uid,'rating':row,'starter':starter,
                                'recorded':sim.appearance_recorded_totals(match,uid,pid,row),
                                'performance_model':match.get('performance_model')})
    return history

@app.get('/api/matches/{fixture_id}')
async def match_report(fixture_id: str):
    s=store.read(); match=next((m for m in s.get('match_history',[]) if m['fixture_id']==fixture_id),None)
    if not match: raise HTTPException(404,'No completed match report.')
    result={k:v for k,v in match.items() if k not in ('spatial_private','spatial_last_pass','spatial_shot_assist')}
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

@app.get('/api/tactics-config')
async def tactics_config():
    from app.tactics import config
    return config()

@app.get('/api/formations')
async def formations(): return FORMATIONS

@app.get('/api/logo/{club}')
async def club_logo(club: str): return {'url':logo(club)}


def perform(s, action, payload, actor, is_admin):
    uid = str(actor['id'])
    admin_actions={'register','draw','nominate','pause_auction','resume_auction','unsold','undo_sale','create_fixtures','advance','start_match','pause_match','resume_match','speed','trades_enabled','queue_add','queue_remove','queue_next','fill_apply','fill_undo'}
    if action in admin_actions and not is_admin: raise HTTPException(403,'Organizer access required.')
    if action == 'register':
        target=str(payload.get('user_id','')); d.need(target.isdigit() and 1 <= len(target) <= 20, 'Enter a valid Discord user ID.'); d.register(s,target,payload.get('name',''))
    elif action == 'draw': d.draw(s, bool(payload.get('all',True)))
    elif action == 'nominate': d.nominate(s,payload.get('player_id'))
    elif action == 'bid': return d.bid(s,uid,payload.get('amount'),payload.get('lot_id'),payload.get('key'))
    elif action == 'pause_auction': d.pause_lot(s)
    elif action == 'resume_auction': d.resume_lot(s)
    elif action == 'unsold': d.settle(s,True)
    elif action == 'undo_sale': d.undo_sale(s,payload.get('lot_id'))
    elif action == 'lineup': d.save_lineup(s,uid,payload.get('formation'),payload.get('lineup'),payload.get('tactics'))
    elif action == 'watch':
        m=d.manager(s,uid); pid=payload.get('player_id'); d.need(pid in CATALOG,'Player not found.')
        if pid in m['watchlist']: m['watchlist'].remove(pid)
        else: m['watchlist'].append(pid)
    elif action == 'create_fixtures': d.league_fixtures(s,payload.get('format'))
    elif action == 'advance': d.advance(s)
    elif action == 'start_match': sim.start(s,payload.get('fixture_id'))
    elif action in ('pause_match','resume_match'):
        m=s.get('match'); d.need(m and m['status'] in ('live','paused'),'No active match.')
        m['status']='paused' if action=='pause_match' else 'live'; m['last_tick']=time.time(); d.note(s, f"Match {m['status']} by organizer.", 'pause')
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
        pid=payload.get('player_id'); d.need(pid in CATALOG,'Player not found.'); d.need(pid not in s['queue'],'Already in queue.')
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
    return {'ok':True}


@app.get('/api/my-watchlist')
async def my_watchlist(request: Request):
    user=await current_user(request)
    m=d.manager(store.read(),str(user['id']))
    return JSONResponse(m['watchlist'], headers={'Cache-Control':'no-store'})


@app.get('/api/my-trades')
async def my_trades(request: Request):
    user=await current_user(request); uid=str(user['id']); s=store.read()
    return [t for t in s['trades'] if uid in (t['from'],t['to'])]

@app.get('/api/admin/export')
async def export_event(request: Request):
    user=await current_user(request)
    if str(user['id']) not in ADMIN_IDS: raise HTTPException(403,'Organizer access required.')
    return JSONResponse(store.read(),headers={'Cache-Control':'no-store','Content-Disposition':'attachment; filename="auction-event.json"'})

@app.get('/api/admin/fill-preview')
async def fill_preview(request: Request):
    user=await current_user(request)
    if str(user['id']) not in ADMIN_IDS: raise HTTPException(403,'Organizer access required.')
    s=store.read(); return {'version':s['version'], 'plan':d.fill_plan(s)}

@app.post('/api/action/{action}')
async def action(action: str, request: Request):
    verify_csrf(request); user=await current_user(request)
    try: payload=await request.json()
    except Exception: raise HTTPException(400,'Invalid JSON.')
    if not isinstance(payload,dict): raise HTTPException(400,'Invalid request.')
    global storage_failed_at
    try:
        if storage_failed_at is not None: raise HTTPException(503,'Event storage is recovering. Please wait.')
        with store.transaction() as s: result=perform(s,action,payload,user,str(user['id']) in ADMIN_IDS)
    except SQLAlchemyError:
        storage_failed_at = storage_failed_at or time.time()
        raise HTTPException(503,'Event storage is unavailable; no bid was accepted. Please wait.')
    await broadcast(); return result

@app.get('/internal/trades/{uid}')
async def internal_trades(uid: str, request: Request):
    token=request.headers.get('x-internal-secret','')
    if not INTERNAL_SECRET or not secrets.compare_digest(INTERNAL_SECRET,token): raise HTTPException(403,'Unauthorized.')
    if not uid.isdigit(): raise HTTPException(400,'Invalid user ID.')
    return [t for t in store.read()['trades'] if uid in (t['from'],t['to']) and t['status']=='pending']

@app.post('/internal/action/{action}')
async def internal_action(action: str, request: Request):
    token=request.headers.get('x-internal-secret','')
    if not INTERNAL_SECRET or not secrets.compare_digest(INTERNAL_SECRET,token): raise HTTPException(403,'Unauthorized.')
    if storage_failed_at is not None: raise HTTPException(503,'Event storage is recovering.')
    data=await request.json(); actor=data.get('actor',{}); payload=data.get('payload',{})
    if not isinstance(actor,dict) or not str(actor.get('id','')).isdigit(): raise HTTPException(400,'Invalid actor.')
    with store.transaction() as s: result=perform(s,action,payload,actor,str(actor['id']) in ADMIN_IDS)
    await broadcast(); return result

@app.websocket('/ws')
async def websocket(ws: WebSocket):
    await ws.accept(); connections.add(ws)
    try:
        await ws.send_json(snapshot(store.read()))
        while True: await ws.receive_text()
    except WebSocketDisconnect: pass
    finally: connections.discard(ws)
