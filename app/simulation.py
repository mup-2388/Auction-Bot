"""Match lifecycle and legacy event engine. New matches use app.spatial.

Both engines persist authoritative state and support the shared match lifecycle.
Neither is an FL26 or calibrated real-football simulation.
"""
import random
import time
import uuid
from app.catalog import CATALOG
from app.formations import FORMATIONS
from app.domain import RuleError, manager, need, note, is_gk


def formation_slots(formation):
    rows = sorted(FORMATIONS[formation]['rows'], key=lambda row: row['y'], reverse=True)
    return [slot['pos'] for row in rows for slot in row['slots']]

def fit(pid, role):
    p=CATALOG[pid]; aliases={'LWF':'LW','RWF':'RW','CF':'ST','CDM':'DM','CAM':'AM'}
    positions={p.get('position',''),*(p.get('alt_positions') or [])}
    if role in positions or aliases.get(role) in positions: return 1.0
    if role=='GK': return .45
    families=[{'CB','LB','RB','LWB','RWB'},{'CM','CDM','CAM','DM','AM','LM','RM'},{'ST','CF','SS','LW','RW','LWF','RWF'}]
    return .91 if any(role in family and positions.intersection(family) for family in families) else .78

def strength(ids, kind, roles=None):
    keys = {'attack': ('Finishing', 'OffensiveAwareness', 'Dribbling', 'Acceleration'), 'midfield': ('LowPass','BallControl','TightPossession'), 'defence': ('DefensiveAwareness','BallWinning','PhysicalContact'), 'keeper': ('GKAwareness','GKReflexes','GKReach')}
    if not ids: return 45
    scores = []
    for i,pid in enumerate(ids):
        p = CATALOG[pid]; stats = p.get('all_stats') or {}
        scores.append(sum(float(stats.get(k, p.get('ovr', 60))) for k in keys[kind]) / len(keys[kind]) * (fit(pid,roles[i]) if roles else 1))
    return sum(scores) / len(scores)


def start(s, fixture_id):
    need(not s.get('match') or s['match']['status'] == 'finished', 'Another match is in progress.')
    f = next((f for f in s['fixtures'] if f['id'] == fixture_id), None)
    need(f and f['status'] == 'scheduled', 'Fixture is not available.')
    need(not any(x['round'] < f['round'] and x['status'] != 'finished' for x in s['fixtures']), 'Complete the previous matchday before starting this fixture.')
    home, away = manager(s,f['home']), manager(s,f['away'])
    for m in (home,away):
        need(len(m['players']) == 16 and sum(is_gk(p) for p in m['players']) >= 2, f"{m['club']} needs 16 players including two goalkeepers.")
        need(len(m['lineup']) == 11 and all(x in m['players'] for x in m['lineup']), f"{m['club']} needs a valid starting XI.")
    from app.tactics import from_saved
    s['match'] = {'id': uuid.uuid4().hex, 'fixture_id': fixture_id, 'home': home['id'], 'away': away['id'], 'lineups': {home['id']: home['lineup'][:], away['id']: away['lineup'][:]}, 'bench': {home['id']: [p for p in home['players'] if p not in home['lineup']], away['id']: [p for p in away['players'] if p not in away['lineup']]}, 'tactics': {home['id']: from_saved(home['tactics']), away['id']: from_saved(away['tactics'])}, 'formations': {home['id']:home['formation'],away['id']:away['formation']}, 'subs': {home['id']: 0, away['id']: 0}, 'pending': {}, 'score': [0,0], 'minute': 0, 'tick': 0, 'seed': random.SystemRandom().randrange(2**32), 'engine_version': '0.2', 'status': 'live', 'speed': 1, 'last_tick': time.time(), 'elapsed': 0, 'events': [], 'stats': {home['id']: {'shots': 0, 'on_target': 0, 'goals': 0}, away['id']: {'shots': 0, 'on_target': 0, 'goals': 0}}}
    s['match']['rating_model']=2
    s['match']['performance_model']=2
    s['match']['touchline_model']=1
    s['match']['manager_discipline']={uid:{'yellows':0,'sent_off':False} for uid in (home['id'],away['id'])}
    for uid in (home['id'],away['id']): s['match']['stats'][uid]['offsides']=0
    s['match']['performance']={uid:{pid:{'starter':True} for pid in s['match']['lineups'][uid]} for uid in (home['id'],away['id'])}
    f['status'] = 'live'
    from app import spatial
    spatial.initialize(s['match'])
    add(s['match'], 'kickoff', 'Kick-off. The match is underway.')
    note(s, f"{home['club']} vs {away['club']} has kicked off.", 'match')


def add(match, kind, text, team=None, player=None, **extra):
    event={'id': len(match['events'])+1, 'minute': match['minute'], 'type': kind, 'text': text, 'team': team, 'player': player}
    if match.get('clock_label') is not None:event['minute_label']=match['clock_label']
    event.update(extra); match['events'].append(event)


def request_lineup_change(s, uid, lineup, expected):
    """Queue positional swaps and up to the remaining substitutions at a stoppage."""
    m=s.get('match');uid=str(uid)
    need(m and m['status'] in ('live','paused'), 'There is no active match.')
    need(uid in (m['home'],m['away']), 'Only a participating manager can change their team.')
    current=m['lineups'][uid];bench=m['bench'][uid]
    need(isinstance(expected,list) and expected==current, 'The lineup changed; reopen the matchday editor.')
    need(uid not in m['pending'], 'A lineup change is already waiting for a stoppage.')
    need(isinstance(lineup,list) and len(lineup)==11 and all(isinstance(x,str) for x in lineup) and len(set(lineup))==11, 'Choose exactly 11 different players.')
    need(all(pid in current or pid in bench for pid in lineup), 'Only on-field players and available substitutes can be selected.')
    need(is_gk(lineup[0]), 'The goalkeeper slot requires a goalkeeper.')
    outgoing=[pid for pid in current if pid not in lineup]
    incoming=[pid for pid in lineup if pid not in current]
    need(len(outgoing)==len(incoming), 'Each substitution needs one player off and one player on.')
    need(len(incoming)<=3-m['subs'][uid], 'This would exceed your three-substitution limit.')
    dismissed=set(m.get('dismissed',{}).get(uid,[]))
    need(all(pid in lineup and lineup.index(pid)==current.index(pid) for pid in dismissed if pid in current), 'A sent-off player cannot be replaced or moved.')
    need(lineup!=current, 'There are no lineup changes to submit.')
    m['pending'][uid]={'lineup':lineup[:], 'expected':current[:], 'off':outgoing, 'on':incoming}


def request_sub(s, uid, off, on):
    # Backward-compatible single-substitution API.
    m=s.get('match');uid=str(uid)
    need(m and m['status'] in ('live','paused') and uid in (m['home'],m['away']), 'No active match for this manager.')
    need(off in m['lineups'][uid] and on in m['bench'][uid], 'Choose an on-field player and an available substitute.')
    lineup=m['lineups'][uid][:];lineup[lineup.index(off)]=on
    request_lineup_change(s,uid,lineup,m['lineups'][uid][:])


def apply_subs(m):
    for uid, change in list(m['pending'].items()):
        # Existing snapshots may contain an old single-substitution request.
        if isinstance(change.get('off'),str):
            off,on=change['off'],change['on'];current=m['lineups'][uid]
            if off not in current or on not in m['bench'][uid] or m['subs'][uid]>=3:
                del m['pending'][uid];continue
            lineup=current[:];lineup[lineup.index(off)]=on
            change={'lineup':lineup,'expected':current[:],'off':[off],'on':[on]}
        current=m['lineups'][uid];incoming=change['on'];outgoing=change['off']
        dismissed=set(m.get('dismissed',{}).get(uid,[]))
        red_slot_unchanged=all(pid in change['lineup'] and change['lineup'].index(pid)==current.index(pid) for pid in dismissed if pid in current)
        if current==change['expected'] and red_slot_unchanged and all(pid in m['bench'][uid] for pid in incoming) and m['subs'][uid]+len(incoming)<=3:
            m['lineups'][uid]=change['lineup'][:]
            m['bench'][uid]=[pid for pid in m['bench'][uid] if pid not in incoming]
            m['subs'][uid]+=len(incoming)
            for pid in incoming:
                if 'performance' in m:m['performance'][uid].setdefault(pid,{'starter':False})
            if len(incoming)==1:
                add(m,'substitution',f"{CATALOG[incoming[0]]['name']} replaces {CATALOG[outgoing[0]]['name']}.",uid,incoming[0])
            elif incoming:
                add(m,'substitution',f"{', '.join(CATALOG[p]['name'] for p in incoming)} replace {', '.join(CATALOG[p]['name'] for p in outgoing)}.",uid)
            if not incoming or any(current.index(pid)!=m['lineups'][uid].index(pid) for pid in current if pid in m['lineups'][uid]):
                add(m,'lineup_change','Players change positions on the pitch.',uid)
        del m['pending'][uid]


def _clamp(value, low, high): return max(low, min(high, value))


def _visual_positions(m, team, ball, actor=None, receiver=None, target=None, celebrate=False):
    """Formation/tactic-shaped positions for the current event, not a physics solver."""
    result={}
    for uid in (m['home'],m['away']):
        home=uid==m['home']; rows=sorted(FORMATIONS[m['formations'][uid]]['rows'],key=lambda x:x['y'],reverse=True)
        slots=[(slot,row['y']) for row in rows for slot in row['slots']]
        tactic=m['tactics'][uid]; width={'narrow':.80,'balanced':1.,'wide':1.15}.get(tactic['width'],1.)
        press={'low':.07,'balanced':.13,'high':.20}.get(tactic['press'],.13)
        positions=[]
        for i, (slot,y) in enumerate(slots):
            x=(.045 if home else .955) if i==0 else ((.045 + (1-y)*.42) if home else (.955-(1-y)*.42))
            cross=.5+(slot['x']-.5)*width*.84
            if i:
                x+=(ball[0]-.5)*(press if uid!=team else .24)
                cross+=(ball[1]-.5)*(.13 if uid!=team else .09)
            positions.append([round(_clamp(x,.035,.965),3),round(_clamp(cross,.06,.94),3)])
        if uid==team and actor in m['lineups'][uid]:
            positions[m['lineups'][uid].index(actor)]=list(ball)
        if uid==team and receiver in m['lineups'][uid] and target:
            positions[m['lineups'][uid].index(receiver)]=list(target)
        if celebrate and uid==team and actor in m['lineups'][uid]:
            x,y=ball
            for i in range(1,len(positions)):
                if i!=m['lineups'][uid].index(actor):
                    positions[i]=[round(_clamp(x-.035*(1+i%3)*(1 if home else -1),.04,.96),3),round(_clamp(y+(i%4-1.5)*.035,.06,.94),3)]
        result[uid]=positions
    return result


def _emit(m, kind, text, team, actor, origin, destination, receiver=None, celebrate=False, **extra):
    origin=[round(float(x),3) for x in origin]; destination=[round(float(x),3) for x in destination]
    visual={'from':origin,'to':destination,'players':_visual_positions(m,team,origin,actor,receiver,destination,celebrate),'kind':kind}
    add(m,kind,text,team,actor,visual=visual,**extra)


def _stat_defaults(m):
    for uid in (m['home'],m['away']):
        stats=m['stats'][uid]
        for key in ('possession_ticks','passes','completed_passes','tackles','fouls','corners','throw_ins','saves','xg','xa'):
            stats.setdefault(key,0)


def step(s):
    m=s.get('match')
    if not m or m['status']!='live': return False
    if m.get('engine_version') in ('spatial-1','spatial-2','spatial-3','spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11'):
        from app import spatial
        return spatial.advance(s,2*m['speed'])
    m['tick']+=1; m['minute']+=1; rng=random.Random(m['seed']+m['tick']*104729)
    _stat_defaults(m)
    if 'phase' not in m:
        uid=m['home']; m['phase']={'team':uid,'carrier':m['lineups'][uid][-1],'ball':[.50,.50],'restart':'kickoff','last_passer':None}
    phase=m['phase']; uid=phase['team']; other=m['away'] if uid==m['home'] else m['home']
    home=uid==m['home']; direction=1 if home else -1; team=manager(s,uid)['club']; opponent=manager(s,other)['club']
    if phase.get('carrier') not in m['lineups'][uid]: phase['carrier']=m['lineups'][uid][1]
    carrier=phase['carrier']; p=CATALOG[carrier]; start=phase['ball']; ball=list(start); stat=m['stats'][uid]
    stat['possession_ticks']+=1
    def change_possession(at, restart=None, keeper=False):
        target=m['lineups'][other][0] if keeper else rng.choice(m['lineups'][other][1:])
        m['phase']={'team':other,'carrier':target,'ball':at,'restart':restart,'last_passer':None}
    restart=phase.get('restart'); phase['restart']=None
    progress=ball[0] if home else 1-ball[0]
    # Shots are modelled as probabilities: xG is the exact pre-shot scoring chance.
    if restart=='penalty' or (progress>.62 and rng.random()<.38):
        goal_x=1.0 if home else 0.0
        role=formation_slots(m['formations'][uid])[m['lineups'][uid].index(carrier)]
        finishing=float((p.get('all_stats') or {}).get('Finishing',p.get('ovr',60)))*fit(carrier,role)
        keeper=strength([m['lineups'][other][0]],'keeper')
        xg=.76 if restart=='penalty' else _clamp(.055+(progress-.62)*.55+(finishing-keeper)/500,.04,.42)
        on_prob=max(xg+.01,_clamp(.42+(finishing-65)/200,.30,.75))
        on_target=rng.random()<on_prob
        goal=on_target and rng.random()<min(.99,xg/on_prob)
        if restart=='penalty':
            # Penalties have a high target probability; conditional scoring keeps xG meaningful.
            on_target=True; goal=rng.random()<xg
        stat['shots']+=1;stat['xg']=round(stat['xg']+xg,4)
        assister=phase.get('last_passer')
        if assister and assister!=carrier: stat['xa']=round(stat['xa']+xg,4)
        if on_target: stat['on_target']+=1
        if goal:
            stat['goals']+=1; m['score'][0 if home else 1]+=1
            dest=[1.012 if home else -.012,.5];_emit(m,'goal',f"GOAL! {p['name']} scores {'from the spot ' if restart=='penalty' else ''}for {team}.",uid,carrier,start,dest,celebrate=True,xg=round(xg,4),assist=assister,set_piece=restart)
            m['phase']={'team':other,'carrier':m['lineups'][other][-1],'ball':[.5,.5],'restart':'kickoff','last_passer':None}
        elif on_target:
            dest=[.95 if home else .05,.5];m['stats'][other]['saves']+=1
            corner=rng.random()<.32
            _emit(m,'save' if corner else 'catch',f"{p['name']} shoots — the {opponent} goalkeeper {'pushes it behind for a corner' if corner else 'catches it'}!",uid,carrier,start,dest,xg=round(xg,4),assist=assister,set_piece=restart)
            if corner:
                stat['corners']+=1;phase.update({'ball':[.98 if home else .02,.05 if rng.random()<.5 else .95],'restart':'corner','last_passer':None})
            else: change_possession(dest,keeper=True)
        else:
            dest=[goal_x,.24 if rng.random()<.5 else .76];_emit(m,'shot',f"{p['name']} shoots wide for {team}.",uid,carrier,start,dest,xg=round(xg,4),assist=assister,set_piece=restart)
            if rng.random()<.18:
                stat['corners']+=1;phase.update({'ball':[.98 if home else .02,.05 if rng.random()<.5 else .95],'restart':'corner','last_passer':None})
            else: change_possession([.95 if home else .05,.5],restart='goal_kick',keeper=True)
        apply_subs(m)
    elif not restart and rng.random()<.08:
        defender=rng.choice(m['lineups'][other][1:]);m['stats'][other]['fouls']+=1
        penalty=progress>.78 and .25<ball[1]<.75 and rng.random()<.32
        phase['restart']='penalty' if penalty else 'free_kick';phase['last_passer']=None
        _emit(m,'foul',f"Foul on {p['name']}! {'Penalty to' if penalty else 'Free kick to'} {team}.",uid,carrier,start,start,defender=defender)
        apply_subs(m)
    elif not restart and rng.random()<_clamp(.10 + (strength(m['lineups'][other][1:],'defence',formation_slots(m['formations'][other])[1:])-65)/500 + {'low':-.02,'balanced':0,'high':.03}.get(m['tactics'][other]['press'],0),.04,.20):
        defender=rng.choice(m['lineups'][other][1:]);m['stats'][other]['tackles']+=1
        _emit(m,'tackle',f"{CATALOG[defender]['name']} wins the ball from {p['name']}.",other,defender,start,start)
        change_possession(start);m['phase']['carrier']=defender
    elif not restart and rng.random()<.06:
        m['stats'][other]['throw_ins']+=1;dest=[ball[0],.04 if ball[1]<.5 else .96]
        _emit(m,'out',f"The ball goes out. Throw-in for {opponent}.",other,None,start,dest)
        change_possession(dest,restart='throw_in');apply_subs(m)
    else:
        candidates=[x for x in m['lineups'][uid][1:] if x!=carrier]
        recipient=rng.choice(candidates) if candidates else carrier
        tactic=m['tactics'][uid]; advance=.18 if tactic['style']=='counter' else .14
        if restart in ('corner','free_kick'): advance=.13
        spread={'narrow':.15,'balanced':.23,'wide':.30}.get(tactic['width'],.23)
        dest=[_clamp(ball[0]+direction*rng.uniform(-.045,advance),.08,.92),_clamp(ball[1]+rng.uniform(-spread,spread),.08,.92)]
        if restart=='kickoff': dest=[.46 if home else .54,.5]
        role=formation_slots(m['formations'][uid])[m['lineups'][uid].index(carrier)]
        pass_quality=float((p.get('all_stats') or {}).get('LowPass',p.get('ovr',60)))*fit(carrier,role);chance=_clamp(.68+(pass_quality-60)/200+(.025 if tactic['style']=='possession' else 0),.60,.94)
        stat['passes']+=1
        names={'corner':'Corner','free_kick':'Free kick','throw_in':'Throw-in','goal_kick':'Goal kick','kickoff':'Kick-off'}
        if rng.random()<chance or restart:
            stat['completed_passes']+=1
            text=f"{names[restart]}: {p['name']} finds {CATALOG[recipient]['name']}." if restart in names else f"{p['name']} passes to {CATALOG[recipient]['name']} for {team}."
            _emit(m,restart or 'pass',text,uid,carrier,start,dest,recipient)
            phase.update({'carrier':recipient,'ball':dest,'last_passer':carrier})
        else:
            defender=rng.choice(m['lineups'][other][1:]);_emit(m,'interception',f"{CATALOG[defender]['name']} intercepts {p['name']}'s pass.",other,defender,start,dest)
            change_possession(dest);m['phase']['carrier']=defender
    # A penalty awarded at the end of regulation is taken before full time.
    if m['minute']>=90 and m['phase'].get('restart')!='penalty':
        finish_match(s,m,m['seed']+m['tick']*104729,rng=rng)
    return True



def record_performance(m,uid,pid,key,amount=1):
    """Only record observed events for a known participant; legacy matches lack this data."""
    row=m.get('performance',{}).get(uid,{}).get(pid)
    if row is not None:row[key]=round(row.get(key,0)+amount,4)


# Events which break an older report's shot-to-goal assist chain. Older spatial
# reports put the assister on the shot, while newer ones put it on the goal;
# the legacy 0.2 engine put an explicit (possibly null) assist on every goal.
ASSIST_CHAIN_BREAKS = {
    'goal','save','catch','block','interception','tackle','foul','offside','out',
    'throw_in','corner','goal_kick','free_kick','penalty','kickoff','halftime',
    'fulltime','added_time','substitution','lineup_change','penalties',
    'yellow_card','red_card','manager_yellow','manager_red','ball_recovery','turnover',
    'pass','carry',
}


def _recorded_event_player(event):
    for key in ('player','pid','player_id'):
        value=event.get(key)
        if isinstance(value,str) and value:return value
    return None


def _recorded_assist(event):
    """Return (is_explicitly_recorded, player_id); never infer an assister."""
    explicit_null=False
    for key in ('assist','assist_id','assister'):
        if key not in event:continue
        value=event.get(key)
        if value is None or value=='':explicit_null=True
        elif isinstance(value,str) and value in CATALOG:return True,value
    return (True,None) if explicit_null else (False,None)


def _correlated_shot(events,index,goal):
    """Find the nearest uninterrupted shot by the same team and scorer."""
    for previous in reversed(events[:index]):
        if not isinstance(previous,dict):return None
        kind=previous.get('type')
        if kind=='shot':
            if previous.get('team')==goal.get('team') and _recorded_event_player(previous)==_recorded_event_player(goal):
                return previous
            return None
        if kind in ASSIST_CHAIN_BREAKS:return None
    return None


def _appearance_goal_evidence(match):
    """Inspect the persisted report once: deduplicated goals, explicit assists and coverage."""
    events=match.get('events') if isinstance(match.get('events'),list) else []
    teams={match.get('home'),match.get('away')}
    goals=[];seen=set()
    for index,event in enumerate(events):
        if not isinstance(event,dict) or event.get('type')!='goal':continue
        identity=('id',str(event.get('id'))) if event.get('id') is not None else ('index',index)
        if identity in seen:continue
        seen.add(identity)
        player=_recorded_event_player(event)
        known,assist=_recorded_assist(event)
        if not known:
            shot=_correlated_shot(events,index,event)
            known,assist=_recorded_assist(shot) if shot else (False,None)
        if assist==player:known,assist=True,None
        goals.append({'team':event.get('team'),'player':player,'assist':assist,'assist_known':known})
    score=match.get('score');score_total=None
    if isinstance(score,(list,tuple)) and len(score)>=2:
        try:
            total=sum(float(x) for x in score[:2])
            if total>=0 and total.is_integer():score_total=int(total)
        except (TypeError,ValueError):pass
    full_log=any(isinstance(e,dict) and e.get('type')=='fulltime' for e in events)
    goals_complete=bool(full_log and score_total is not None and len(goals)==score_total and
                        all(g['team'] in teams and g['player'] in CATALOG for g in goals))
    assists_complete=goals_complete and all(g['assist_known'] for g in goals)
    return goals,goals_complete,assists_complete


def _recorded_count(value):
    try:
        number=float(value)
        return int(number) if number>=0 and number.is_integer() else 0
    except (TypeError,ValueError):return 0


def appearance_recorded_totals(match,uid,pid,row=None):
    """Coverage-aware goals/assists for one appearance, without mutating persisted data.

    A complete model-2 ledger is authoritative, including its known zeroes. Older
    appearances use the union of explicit per-player ledger counters and goal
    events, taking a maximum rather than a sum so one contribution is never
    counted twice. `complete` means definitive for that appearance; `recorded`
    means a known lower bound from incomplete records; `unavailable` means that
    a zero would be an invention.
    """
    performance=match.get('performance')
    performance_row=performance.get(uid,{}).get(pid) if isinstance(performance,dict) else None
    ledger=None
    if match.get('performance_model')==2:
        if isinstance(row,dict) and isinstance(row.get('events'),dict):ledger=row['events']
        elif isinstance(performance_row,dict):ledger=performance_row
    if ledger is not None:
        result={}
        for key in ('goals','assists'):
            count=_recorded_count(ledger.get(key))
            result[key]={'count':count,'status':'complete','source':'performance','known_zero':count==0}
        return result
    goals,goals_complete,_=_appearance_goal_evidence(match)
    own_goals=[g for g in goals if g['team']==uid]
    event_goals=sum(g['player']==pid for g in own_goals)
    event_assists=sum(g['assist']==pid and g['assist_known'] for g in own_goals)
    partial=row.get('events') if isinstance(row,dict) and isinstance(row.get('events'),dict) else performance_row
    ledger_goals=_recorded_count(partial.get('goals')) if isinstance(partial,dict) and 'goals' in partial else None
    ledger_assists=_recorded_count(partial.get('assists')) if isinstance(partial,dict) and 'assists' in partial else None
    goal_count=max(event_goals,ledger_goals or 0)
    assist_count=max(event_assists,ledger_assists or 0)
    assists_complete=goals_complete and all(g['assist_known'] for g in own_goals)
    goal_known=goals_complete or bool(own_goals) or ledger_goals is not None
    assist_known=assists_complete or event_assists>0 or ledger_assists is not None or any(g['assist_known'] for g in own_goals)
    source='events+ledger' if isinstance(partial,dict) and goals else 'events' if goals else 'ledger' if isinstance(partial,dict) else None
    return {
        'goals':{'count':goal_count,'status':'complete' if goals_complete else 'recorded' if goal_known else 'unavailable',
                 'source':source,'known_zero':goals_complete and goal_count==0},
        'assists':{'count':assist_count,'status':'complete' if assists_complete else 'recorded' if assist_known else 'unavailable',
                   'source':source,'known_zero':assists_complete and assist_count==0},
    }


def manager_dissent(m, ev, steps):
    """Occasional separate, seeded touchline incident; never consumes the physics RNG."""
    if not m.get('touchline_model') or ev.get('type') not in ('foul', 'offside'):
        return None
    uid=ev.get('uid')
    discipline=m.get('manager_discipline',{}).get(uid)
    if not discipline or discipline.get('sent_off'):
        return None
    # Only a small share of referee decisions generate dissent, not every bad result.
    if random.Random(f"{m['seed']}:{steps}:{uid}:manager-dissent").random() >= .035:
        return None
    discipline['yellows'] += 1
    discipline['sent_off'] = discipline['yellows'] >= 2
    return {'type':'manager_red' if discipline['sent_off'] else 'manager_yellow',
            'uid':uid,'pid':None,'t':ev.get('t',0),'period':ev.get('period',1)}

def player_ratings(m):
    """Transparent game estimate; not an objective real-world match rating."""
    ratings={}
    for uid,players in m.get('performance',{}).items():
        ratings[uid]=[]
        for pid,counts in players.items():
            value=(6.0 + .8*counts.get('goals',0) + .55*counts.get('assists',0)
                   + min(.6,.015*counts.get('completed_passes',0))
                   + min(.7,.12*counts.get('tackles_won',0)+.10*counts.get('interceptions',0)+.08*counts.get('blocks',0))
                   + min(.9,.18*counts.get('saves',0))
                   - .08*counts.get('fouls',0) - .15*counts.get('yellow_cards',0)
                   - .7*counts.get('red_cards',0) - .04*counts.get('offsides',0))
            # Matches started before these outcomes were tracked keep their old
            # formula instead of receiving misleading partial-match penalties.
            if m.get('rating_model')==2:
                value-=min(.8,.10*counts.get('failed_passes',0))
                value-=min(.6,.12*counts.get('missed_shots',0))+.55*counts.get('missed_penalties',0)
            ratings[uid].append({'player':pid,'starter':counts.get('starter',False),
                                 'rating':round(_clamp(value,3.,10.),1),'events':dict(counts)})
    return ratings

def finish_match(s,m,seed,rng=None):
    m['pending']={};m['status']='finished'
    if 'performance' in m:m['ratings']=player_ratings(m)
    m.pop('spatial_shot_assist',None)
    f=next(f for f in s['fixtures'] if f['id']==m['fixture_id'])
    if f['stage']=='Knockout' and m['score'][0]==m['score'][1]:
        winner=m['home'] if (rng or random.Random(seed)).random()<.5 else m['away']
        f['winner']=winner;add(m,'penalties',f"{manager(s,winner)['club']} wins the penalty shootout.",winner)
    else: f['winner']=m['home'] if m['score'][0]>m['score'][1] else m['away'] if m['score'][1]>m['score'][0] else None
    f.update({'status':'finished','home_goals':m['score'][0],'away_goals':m['score'][1]})
    add(m,'fulltime','Full time.');s.setdefault('match_history',[]).append({k:v for k,v in m.items() if k not in ('spatial_private','spatial_last_pass','world')})
    note(s,f"Full time: {manager(s,m['home'])['club']} {m['score'][0]}–{m['score'][1]} {manager(s,m['away'])['club']}.",'match')
