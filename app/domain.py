"""Authoritative event operations. Amounts are integer millions of units."""
import random
import time
import uuid
from app.catalog import CATALOG, CLUBS, public_player
from app.formations import FORMATIONS


class RuleError(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise RuleError(message)


def now(): return time.time()

def note(s, message, kind='info'):
    s['activity'].append({'id': uuid.uuid4().hex, 'at': now(), 'text': message, 'kind': kind})
    s['activity'] = s['activity'][-200:]


def manager(s, uid):
    m = s['managers'].get(str(uid))
    need(m is not None, 'You are not registered for this event.')
    return m


def register(s, uid, name):
    uid = str(uid)
    need(uid not in s['managers'], 'Manager is already registered.')
    need(len(s['managers']) < 32, 'The event already has 32 managers.')
    name = str(name).strip()[:80]
    need(bool(name), 'A name is required.')
    s['managers'][uid] = {'id': uid, 'name': name, 'club': '', 'budget': s['settings']['budget'], 'players': [], 'formation': '4-3-3', 'lineup': [], 'tactics': {'style': 'balanced', 'press': 'balanced', 'width': 'balanced'}, 'watchlist': []}
    note(s, f'{name} joined the event.')


def draw(s, all_at_once=True):
    unassigned = [m for m in s['managers'].values() if not m['club']]
    used = {m['club'] for m in s['managers'].values()}
    clubs = [c for c in CLUBS if c not in used]
    need(unassigned and len(clubs) >= len(unassigned), 'No undrawn managers or not enough clubs.')
    random.SystemRandom().shuffle(clubs)
    for m in (unassigned if all_at_once else unassigned[:1]):
        m['club'] = clubs.pop()
        note(s, f"{m['name']} drew {m['club']}.", 'draw')


def is_gk(pid): return CATALOG[pid].get('position') == 'GK'

def reserve_check(s, m, pid, amount):
    owned = m['players']
    need(len(owned) < 16, 'Your squad is already full.')
    remaining = 15 - len(owned)
    gks = sum(is_gk(x) for x in owned) + int(is_gk(pid))
    need(max(0, 2 - gks) <= remaining, 'You must leave enough squad slots for two goalkeepers.')
    max_bid = m['budget'] - remaining * s['settings']['opening']
    need(amount <= max_bid, f'Your maximum safe bid is {max(0, max_bid)}M, reserving funds for the rest of your squad.')


def nominate(s, pid):
    need(pid in CATALOG, 'Player not found.')
    if s.get('room_pool'):
        from app.player_pools import contains
        need(len(s['managers']) >= 2, 'At least two managers are required to start an auction.')
        need(contains(s, pid), 'Player is outside the selected auction pool.')
    need(not s['lot'] or s['lot']['status'] in ('sold', 'unsold'), 'Finish the current player first.')
    need(not any(x['player_id'] == pid for x in s['sold']), 'Player has already been sold.')
    s['unsold'] = [x for x in s['unsold'] if x != pid]
    s['queue'] = [x for x in s['queue'] if x != pid]
    s['next_at'] = None; s['queue_paused'] = False; s['queue_remaining'] = None
    s['auction_end_reason'] = None
    s['lot'] = {'id': uuid.uuid4().hex, 'player_id': pid, 'price': s['settings']['opening'], 'leader': None, 'status': 'live', 'deadline': now() + s['settings']['duration'], 'remaining': None, 'bids': []}
    note(s, f"{CATALOG[pid]['name']} is up for auction.", 'lot')


def settle(s, force_unsold=False):
    lot = s['lot']
    need(lot and lot['status'] in ('live', 'paused'), 'No active lot.')
    pid = lot['player_id']
    was_paused = lot['status'] == 'paused'
    if lot['leader'] and not force_unsold:
        m = manager(s, lot['leader'])
        reserve_check(s, m, pid, lot['price'])
        need(not any(x['player_id'] == pid for x in s['sold']), 'This player was already sold.')
        m['budget'] -= lot['price']
        m['players'].append(pid)
        s['sold'].append({'player_id': pid, 'manager_id': m['id'], 'price': lot['price'], 'at': now(), 'lot_id': lot['id']})
        lot['status'] = 'sold'
        note(s, f"{CATALOG[pid]['name']} sold to {m['club'] or m['name']} for {lot['price']}M.", 'sold')
    else:
        lot['status'] = 'unsold'
        if pid not in s['unsold']: s['unsold'].append(pid)
        note(s, f"{CATALOG[pid]['name']} is unsold.", 'unsold')
    lot['deadline'] = None
    lot['remaining'] = None
    # Queue first, then the remaining catalog; never repeat sold or unsold lots automatically.
    has_next = bool(s['queue']) or s['settings'].get('auto_pool', True)
    if was_paused: s['queue_paused'] = True
    s['next_at'] = now() + 3 if has_next and not s.get('queue_paused', False) else None
    s['queue_remaining'] = 3 if has_next and s.get('queue_paused', False) else None


def eligible_auto_player(s):
    """Choose the next unsold, not-yet-offered player who someone can afford.

    The deterministic catalog order avoids repeat auctions and is inspectable. Queued
    players take priority; unsold players are only retried by explicit nomination.
    """
    sold = {x['player_id'] for x in s['sold']}
    excluded = sold | set(s['unsold']) | {pid for m in s['managers'].values() for pid in m['players']}
    if s.get('lot'): excluded.add(s['lot']['player_id'])
    managers = [m for m in s['managers'].values() if m['club'] and len(m['players']) < 16 and m['budget'] >= s['settings']['opening']*(16-len(m['players']))]
    if not managers: return None
    for pid in CATALOG:
        if pid in excluded: continue
        if s.get('room_pool'):
            from app.player_pools import contains
            if not contains(s, pid): continue
        for m in managers:
            try:
                reserve_check(s, m, pid, s['settings']['opening'])
                return pid
            except RuleError:
                pass
    return None


def advance_queue(s):
    if s.get('queue_paused') or not s.get('next_at') or s['next_at'] > now(): return False
    need(not s['lot'] or s['lot']['status'] in ('sold','unsold'), 'A lot is still running.')
    sold={x['player_id'] for x in s['sold']}
    while s['queue'] and (s['queue'][0] not in CATALOG or s['queue'][0] in sold):
        s['queue'].pop(0)
    pid=s['queue'][0] if s['queue'] else eligible_auto_player(s) if s['settings'].get('auto_pool', True) else None
    if pid is None:
        s['next_at']=None
        s['auction_end_reason']='No eligible unoffered players or no manager can afford an eligible player.' if s['settings'].get('auto_pool', True) else 'Queue empty.'
        note(s, 'Auction stopped: '+s['auction_end_reason'], 'pause')
        return False
    s['auction_end_reason']=None
    nominate(s, pid)
    return True


def bid(s, uid, amount, lot_id, key):
    need(isinstance(key, str) and 8 <= len(key) <= 128, 'A bid request ID is required.')
    m = manager(s, uid)
    seen = s.setdefault('bid_receipts', {})
    receipt_key = str(uid) + ':' + key
    if receipt_key in seen:
        receipt = seen[receipt_key]
        need(receipt['amount'] == amount and receipt['lot_id'] == lot_id, 'Bid request ID was already used.')
        return receipt
    lot = s['lot']
    need(lot and lot['id'] == lot_id and lot['status'] == 'live', 'This auction is no longer accepting bids.')
    need(now() < lot['deadline'], 'The auction has closed.')
    need(m['club'], 'You need a team from the draw before bidding.')
    need(type(amount) is int, 'Enter a whole number of millions.')
    need(lot['leader'] != str(uid), 'You are already leading.')
    minimum = lot['price'] + 1 if lot['leader'] else s['settings']['opening']
    need(amount >= minimum, f'The minimum bid is {minimum}M.')
    reserve_check(s, m, lot['player_id'], amount)
    lot.update({'price': amount, 'leader': str(uid), 'deadline': now() + s['settings']['duration']})
    lot['bids'].append({'manager_id': str(uid), 'price': amount, 'at': now()})
    note(s, f"{m['club']} bids {amount}M on {CATALOG[lot['player_id']]['name']}.", 'bid')
    receipt = {'amount': amount, 'lot_id': lot_id}
    seen[receipt_key] = receipt
    # Retain recent receipts across pauses and restarts; bounded for free hosting.
    if len(seen) > 20000:
        del seen[next(iter(seen))]
    return receipt


def pause_lot(s):
    lot = s['lot']
    if lot and lot['status'] == 'live':
        need(lot['deadline'] > now(), 'The auction has already reached its deadline.')
        lot['remaining'] = max(0, lot['deadline'] - now()); lot['deadline'] = None; lot['status'] = 'paused'
    elif s.get('next_at') and not s.get('queue_paused'):
        s['queue_remaining'] = max(0, s['next_at'] - now()); s['next_at'] = None; s['queue_paused'] = True
    else:
        raise RuleError('No live lot or queued transition to pause.')
    note(s, 'Auction paused by an organizer.', 'pause')


def resume_lot(s):
    lot = s['lot']
    if lot and lot['status'] == 'paused':
        lot['deadline'] = now() + lot['remaining']; lot['remaining'] = None; lot['status'] = 'live'
    elif s.get('queue_paused') and (s.get('queue') or s['settings'].get('auto_pool', True)):
        s['next_at'] = now() + (s.get('queue_remaining') if s.get('queue_remaining') is not None else 8)
        s['queue_remaining'] = None; s['queue_paused'] = False
    elif lot and lot['status'] in ('sold','unsold') and not s.get('next_at') and s['settings'].get('auto_pool', True):
        s['next_at']=now()+3; s['queue_paused']=False; s['auction_end_reason']=None
    else:
        raise RuleError('No paused lot or queued transition to resume.')
    note(s, 'Auction resumed.', 'pause')


def undo_sale(s, lot_id):
    sale = next((x for x in s['sold'] if x['lot_id'] == lot_id), None)
    need(sale is not None, 'Sale not found.')
    need(not s['match'] and not any(f.get('status') == 'finished' for f in s['fixtures']), 'Cannot undo a sale after matches have started.')
    m = manager(s, sale['manager_id']); pid = sale['player_id']
    need(pid in m['players'], 'Player is no longer in the original squad; undo the transfer first.')
    m['players'].remove(pid); m['budget'] += sale['price']; m['lineup'] = [x for x in m['lineup'] if x != pid]
    s['sold'].remove(sale)
    if pid not in s['unsold']: s['unsold'].append(pid)
    note(s, f"Sale of {CATALOG[pid]['name']} was reversed and refunded.", 'correction')


def save_lineup(s, uid, formation, lineup, tactics):
    m = manager(s, uid)
    need(not s.get('match') or s['match']['status'] == 'finished' or str(uid) not in (s['match']['home'],s['match']['away']), 'Your lineup and tactics are locked during your active match.')
    need(formation in FORMATIONS, 'Unknown formation.')
    need(isinstance(lineup, list) and len(lineup) == 11 and len(set(lineup)) == 11, 'Choose exactly 11 different starters.')
    need(all(p in m['players'] for p in lineup), 'All starters must belong to your team.')
    need(is_gk(lineup[0]), 'The first lineup slot must be a goalkeeper.')
    need(isinstance(tactics, dict), 'Invalid tactics.')
    from app import tactics as tactic_config
    try: validated=tactic_config.validate(tactics, lineup=lineup)
    except (ValueError, TypeError) as exc: raise RuleError(str(exc) or 'Invalid tactics.') from exc
    for assigned in validated.get('player_assignments',{}).values():
        need(all(not is_gk(pid) for pid in assigned), 'Assigned players must be outfield players in the starting XI.')
    m['lineup'] = lineup[:]; m['formation'] = formation; m['tactics'] = validated
    note(s, f"{m['club']} saved their lineup.")


def league_fixtures(s, mode):
    need(not s['fixtures'], 'Fixtures already exist; reset them explicitly before creating new ones.')
    teams = [m['id'] for m in s['managers'].values() if m['club']]
    need(len(teams) >= 2, 'At least two drawn teams are needed.')
    need(mode in ('league', 'double', 'knockout', 'groups', 'playoffs'), 'Unknown competition format.')
    s['format'] = mode
    def fixture(a,b,round_no, stage='League', group=None):
        return {'id': uuid.uuid4().hex, 'home':a, 'away':b, 'round': round_no, 'stage':stage, 'group':group, 'status':'scheduled','home_goals':None,'away_goals':None}
    def roundrobin(ids, stage, group=None, offset=0):
        ids = ids[:]
        if len(ids)%2: ids.append(None)
        fixtures=[]
        for r in range(len(ids)-1):
            for i in range(len(ids)//2):
                a,b = ids[i],ids[-1-i]
                if a and b: fixtures.append(fixture(a,b,offset+r+1,stage,group))
            ids = [ids[0], ids[-1], *ids[1:-1]]
        return fixtures
    if mode in ('league','double','playoffs'):
        if mode == 'playoffs': need(len(teams) >= 4, 'Playoffs require at least four teams.')
        fs = roundrobin(teams, 'League')
        if mode == 'double':
            offset = max(x['round'] for x in fs)
            fs += [fixture(x['away'],x['home'],x['round']+offset,'League') for x in list(fs)]
    elif mode == 'knockout':
        random.SystemRandom().shuffle(teams)
        need(len(teams) & (len(teams)-1) == 0, 'Knockout requires a power-of-two number of teams (2, 4, 8, 16, ...).')
        fs = [fixture(teams[i],teams[i+1],1,'Knockout') for i in range(0,len(teams),2)]
    else:
        need(len(teams) >= 4 and len(teams) & (len(teams)-1) == 0, 'Groups require a power-of-two number of teams (4, 8, 16, ...).')
        random.SystemRandom().shuffle(teams)
        fs = []
        def group_name(index):
            result=''
            while True:
                result=chr(65+index%26)+result
                index=index//26-1
                if index<0: return result
        for i in range(0,len(teams),4): fs.extend(roundrobin(teams[i:i+4], 'Group', group_name(i//4)))
    s['fixtures'] = fs
    note(s, f'{mode.title()} fixtures created.')


def standings(s, group=None):
    ids = {x['id'] for x in s['managers'].values() if x['club']}
    if group:
        ids = {f[x] for f in s['fixtures'] if f['group'] == group for x in ('home','away')}
    table = {i:{'manager_id':i,'played':0,'wins':0,'draws':0,'losses':0,'gf':0,'ga':0,'points':0,'form':[]} for i in ids}
    for f in s['fixtures']:
        if f['status'] != 'finished' or f['stage'] not in ('League','Group') or (group and f['group'] != group): continue
        if f['home'] not in table or f['away'] not in table: continue
        a,b = table[f['home']],table[f['away']]; x,y = f['home_goals'],f['away_goals']
        a['played']+=1; b['played']+=1; a['gf']+=x; a['ga']+=y; b['gf']+=y; b['ga']+=x
        if x == y:
            a['draws']+=1; b['draws']+=1; a['points']+=1; b['points']+=1; a['form'].append('D'); b['form'].append('D')
        else:
            winner,loser = (a,b) if x>y else (b,a); winner['wins']+=1; winner['points']+=3; loser['losses']+=1; winner['form'].append('W'); loser['form'].append('L')
    for row in table.values(): row['form']=row['form'][-5:]
    return sorted(table.values(),key=lambda x:(-x['points'], -(x['gf']-x['ga']),-x['gf'], manager(s,x['manager_id'])['club']))


def knockout_advance_plan(s):
    """Return the next full round only for a complete, verified bracket.

    Never infer winners, reorder fixtures, or repair an inconsistent history.
    The tuple is (round number, [(home, away), ...]); None means no safe work.
    This is read-only and can be checked before opening a write transaction.
    """
    if s.get('format') not in ('knockout', 'groups', 'playoffs'):
        return None
    fixtures=s.get('fixtures', [])
    knockout=[f for f in fixtures if f.get('stage')=='Knockout']
    if not knockout or any(not isinstance(f.get('round'), int) or isinstance(f.get('round'), bool) for f in knockout):
        return None
    rounds=sorted({f['round'] for f in knockout})
    first=rounds[0]
    if any(not isinstance(f.get('round'),int) or isinstance(f.get('round'),bool) for f in fixtures):
        return None
    if any(f['round']>=first and f.get('stage')!='Knockout' for f in fixtures):
        return None
    if any(f['round']<first and f.get('status')!='finished' for f in fixtures):
        return None
    if s.get('match') and s['match'].get('status')!='finished':
        return None
    groups=[[f for f in knockout if f['round']==round_no] for round_no in rounds]
    count=len(groups[0])
    if count<1 or (count>16 and not s.get('room_pool')) or count & (count-1) or len(groups)>count.bit_length():
        return None
    managers=s.get('managers',{})
    for index, group in enumerate(groups):
        if rounds[index]!=first+index or len(group)!=count//(2**index):
            return None
        participants=[uid for f in group for uid in (f.get('home'), f.get('away'))]
        if any(uid not in managers for uid in participants) or len(set(participants))!=len(participants):
            return None
        if index:
            previous=groups[index-1]
            if any(f.get('status')!='finished' or f.get('winner') not in (f.get('home'),f.get('away')) for f in previous):
                return None
            if any((f.get('home'),f.get('away'))!=(previous[2*i]['winner'],previous[2*i+1]['winner']) for i,f in enumerate(group)):
                return None
    last=groups[-1]
    if len(last)==1 or any(f.get('status')!='finished' or f.get('winner') not in (f.get('home'),f.get('away')) for f in last):
        return None
    winners=[f['winner'] for f in last]
    return rounds[-1]+1, [(winners[i],winners[i+1]) for i in range(0,len(winners),2)]


def auto_advance_knockout(s):
    """Atomically create a full next round, at most once; do not run a draw."""
    plan=knockout_advance_plan(s)
    if not plan:return False
    round_no,pairs=plan
    for home,away in pairs:
        s['fixtures'].append({'id':uuid.uuid4().hex,'home':home,'away':away,'round':round_no,'stage':'Knockout','group':None,'status':'scheduled','home_goals':None,'away_goals':None})
    note(s, 'The next knockout round was created automatically.', 'match')
    return True


def advance(s):
    need(s['fixtures'] and all(f['status'] == 'finished' for f in s['fixtures']), 'Complete all scheduled fixtures before advancing.')
    if s['format'] == 'playoffs' and not any(f['stage']=='Knockout' for f in s['fixtures']):
        winners = [r['manager_id'] for r in standings(s)[:4]]
        need(len(winners) == 4, 'Playoffs require at least four teams.')
        winners = [winners[0],winners[3],winners[1],winners[2]]
        round_no = max(f['round'] for f in s['fixtures'])+1
    elif s['format'] == 'groups' and not any(f['stage']=='Knockout' for f in s['fixtures']):
        groups=sorted({f['group'] for f in s['fixtures'] if f['group']})
        winners = [row['manager_id'] for group in groups for row in standings(s,group)[:2]]
        need(len(winners)>=2 and len(winners)&(len(winners)-1)==0, 'The number of qualifiers must be a power of two.')
        random.SystemRandom().shuffle(winners)
        round_no = max(f['round'] for f in s['fixtures'])+1
    else:
        last = max((f['round'] for f in s['fixtures'] if f['stage']=='Knockout'), default=0)
        need(last > 0, 'This format has no knockout stage to advance.')
        last_fixtures=[f for f in s['fixtures'] if f['stage']=='Knockout' and f['round']==last]
        if len(last_fixtures)==1 and last_fixtures[0].get('winner'):
            note(s, f"{manager(s,last_fixtures[0]['winner'])['club']} are champions!", 'champion'); return
        need(auto_advance_knockout(s), 'Cannot safely advance this knockout bracket; check fixture order and winners.')
        return
    for i in range(0,len(winners),2):
        s['fixtures'].append({'id':uuid.uuid4().hex,'home':winners[i],'away':winners[i+1],'round':round_no,'stage':'Knockout','group':None,'status':'scheduled','home_goals':None,'away_goals':None})
    note(s, 'The next knockout round is ready.', 'match')


def fill_plan(s):
    need(not s['lot'] or s['lot']['status'] in ('sold','unsold'), 'Finish the current lot before force-filling squads.')
    need(not s.get('next_at'), 'Pause the queued next lot before force-filling squads.')
    need(not s.get('match') or s['match']['status'] == 'finished', 'Cannot fill squads during a match.')
    used={x['player_id'] for x in s['sold']}
    used.update(s.get('queue', []))  # queued lots must remain available for the auction
    if s['lot'] and s['lot']['status'] == 'paused': used.add(s['lot']['player_id'])
    from app.player_pools import contains
    available=sorted((p for p in CATALOG.values() if p['id'] not in used and contains(s, p['id']) and int(p.get('ovr') or 0) <= 70), key=lambda p:(int(p.get('ovr') or 0),p['name']))
    plans=[]
    for m in s['managers'].values():
        need(m['club'], f"Draw a club for {m['name']} before filling squads.")
        count=16-len(m['players']); gks=max(0,2-sum(is_gk(p) for p in m['players']))
        need(count>=gks, f"{m['club']} does not have enough slots left for two goalkeepers.")
        need(m['budget'] >= count*s['settings']['opening'], f"{m['club']} cannot afford the fill at {s['settings']['opening']}M per player.")
        chosen=[]
        for required_gk in [True]*gks+[False]*(count-gks):
            p=next((p for p in available if not required_gk or is_gk(p['id'])),None)
            need(p is not None,'Not enough eligible low-rated players to fill squads.')
            available.remove(p); chosen.append(p['id'])
        if chosen: plans.append({'manager_id':m['id'],'players':chosen,'cost':count*s['settings']['opening']})
    return plans


def fill_apply(s, expected_version):
    need(type(expected_version) is int and expected_version==s['version'], 'The event changed since the preview. Generate a new preview.')
    plan=fill_plan(s); need(plan,'All squads are already full.')
    fill_id=uuid.uuid4().hex
    for item in plan:
        m=manager(s,item['manager_id']); m['budget']-=item['cost']; m['players'].extend(item['players'])
        for pid in item['players']:
            s['sold'].append({'player_id':pid,'manager_id':m['id'],'price':s['settings']['opening'],'at':now(),'lot_id':'fill-'+fill_id+'-'+pid,'fill_id':fill_id})
    s.setdefault('fills',[]).append({'id':fill_id,'plan':plan,'undone':False})
    note(s, f"Organizer filled {sum(len(x['players']) for x in plan)} squad slots at {s['settings']['opening']}M each.", 'correction')
    return {'ok':True,'fill_id':fill_id}


def fill_undo(s, fill_id):
    fill=next((x for x in s.get('fills',[]) if x['id']==fill_id and not x['undone']),None)
    need(fill is not None, 'Fill not found or already undone.')
    need(not s.get('match') and not any(f['status']=='finished' for f in s['fixtures']), 'Cannot undo a fill after matches have started.')
    for item in fill['plan']:
        m=manager(s,item['manager_id'])
        need(all(pid in m['players'] for pid in item['players']), 'A filled player has left their original squad; undo the transfer first.')
    for item in fill['plan']:
        m=manager(s,item['manager_id'])
        for pid in item['players']: m['players'].remove(pid)
        m['lineup']=[pid for pid in m['lineup'] if pid not in item['players']]; m['budget']+=item['cost']
    s['sold']=[sale for sale in s['sold'] if sale.get('fill_id') != fill_id]
    fill['undone']=True
    note(s, 'Organizer reversed a squad fill and refunded its cost.', 'correction')


def offer_trade(s, uid, other, give, receive):
    need(s['trades_enabled'], 'Trading is currently disabled.')
    need(not s.get('match') or s['match']['status']=='finished', 'Trading is locked during a match.')
    a=manager(s,uid); b=manager(s,other)
    need(a['id'] != b['id'], 'Choose another manager.')
    need(give in a['players'] and receive in b['players'], 'Each player must be owned by the offering team.')
    need(give != receive, 'Choose different players.')
    trade={'id':uuid.uuid4().hex[:12], 'from':a['id'], 'to':b['id'], 'give':give, 'receive':receive, 'status':'pending'}
    s['trades'].append(trade)
    note(s, f"{a['club']} offered a trade to {b['club']}.", 'trade')
    return trade


def resolve_trade(s, uid, trade_id, accept):
    need(s['trades_enabled'], 'Trading is currently disabled.')
    need(not s.get('match') or s['match']['status']=='finished', 'Trading is locked during a match.')
    t=next((t for t in s['trades'] if t['id']==trade_id),None)
    need(t and t['status']=='pending' and t['to']==str(uid), 'Pending trade not found for you.')
    a,b=manager(s,t['from']),manager(s,t['to'])
    need(t['give'] in a['players'] and t['receive'] in b['players'], 'The players are no longer available.')
    if accept:
        pa,pb=t['give'],t['receive']
        ag=sum(is_gk(x) for x in a['players'])-int(is_gk(pa))+int(is_gk(pb)); bg=sum(is_gk(x) for x in b['players'])-int(is_gk(pb))+int(is_gk(pa))
        need(ag+16-len(a['players'])>=2 and bg+16-len(b['players'])>=2, 'Trade would make the two-goalkeeper requirement impossible.')
        a['players'].remove(pa); a['players'].append(pb); b['players'].remove(pb); b['players'].append(pa)
        a['lineup']=[x for x in a['lineup'] if x != pa]; b['lineup']=[x for x in b['lineup'] if x != pb]
    t['status']='accepted' if accept else 'rejected'
    note(s, f"Trade between {a['club']} and {b['club']} {t['status']}.", 'trade')
