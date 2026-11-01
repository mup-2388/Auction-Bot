"""Incremental, seeded match engine. This is an original approximation, not FL26.

A simulation tick advances one football minute. Match events and pending substitutions
are persisted with the authoritative event state; clients merely render the result.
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
    home, away = manager(s,f['home']), manager(s,f['away'])
    for m in (home,away):
        need(len(m['players']) == 16 and sum(is_gk(p) for p in m['players']) >= 2, f"{m['club']} needs 16 players including two goalkeepers.")
        need(len(m['lineup']) == 11 and all(x in m['players'] for x in m['lineup']), f"{m['club']} needs a valid starting XI.")
    s['match'] = {'id': uuid.uuid4().hex, 'fixture_id': fixture_id, 'home': home['id'], 'away': away['id'], 'lineups': {home['id']: home['lineup'][:], away['id']: away['lineup'][:]}, 'bench': {home['id']: [p for p in home['players'] if p not in home['lineup']], away['id']: [p for p in away['players'] if p not in away['lineup']]}, 'tactics': {home['id']: home['tactics'].copy(), away['id']: away['tactics'].copy()}, 'formations': {home['id']:home['formation'],away['id']:away['formation']}, 'subs': {home['id']: 0, away['id']: 0}, 'pending': {}, 'score': [0,0], 'minute': 0, 'tick': 0, 'seed': random.SystemRandom().randrange(2**32), 'engine_version': '0.1', 'status': 'live', 'speed': 1, 'last_tick': time.time(), 'elapsed': 0, 'events': [], 'stats': {home['id']: {'shots': 0, 'on_target': 0, 'goals': 0}, away['id']: {'shots': 0, 'on_target': 0, 'goals': 0}}}
    f['status'] = 'live'
    add(s['match'], 'kickoff', 'Kick-off. The match is underway.')
    note(s, f"{home['club']} vs {away['club']} has kicked off.", 'match')


def add(match, kind, text, team=None, player=None):
    match['events'].append({'id': len(match['events'])+1, 'minute': match['minute'], 'type': kind, 'text': text, 'team': team, 'player': player})


def request_sub(s, uid, off, on):
    m = s.get('match'); uid = str(uid)
    need(m and m['status'] in ('live','paused'), 'There is no active match.')
    need(uid in (m['home'], m['away']), 'Only a participating manager can substitute.')
    need(m['subs'][uid] < 3, 'You have used all three substitutions.')
    need(off in m['lineups'][uid] and on in m['bench'][uid], 'Choose an on-field player and an available substitute.')
    need(uid not in m['pending'], 'A substitution is already waiting for a stoppage.')
    m['pending'][uid] = {'off': off, 'on': on}


def apply_subs(m):
    for uid, change in list(m['pending'].items()):
        off,on = change['off'],change['on']
        if off in m['lineups'][uid] and on in m['bench'][uid] and m['subs'][uid] < 3:
            i = m['lineups'][uid].index(off); m['lineups'][uid][i] = on; m['bench'][uid].remove(on); m['subs'][uid] += 1
            add(m,'substitution',f"{CATALOG[on]['name']} replaces {CATALOG[off]['name']}.", uid, on)
        del m['pending'][uid]


def step(s):
    m = s.get('match')
    if not m or m['status'] != 'live': return False
    m['tick'] += 1; m['minute'] += 1
    rng = random.Random(m['seed'] + m['tick'] * 104729)
    home,away = m['home'],m['away']
    roles_home=formation_slots(m['formations'][home]); roles_away=formation_slots(m['formations'][away])
    mid_home = strength(m['lineups'][home][1:], 'midfield',roles_home[1:]); mid_away = strength(m['lineups'][away][1:], 'midfield',roles_away[1:])
    if m['tactics'][home]['style'] == 'possession': mid_home += 3
    if m['tactics'][away]['style'] == 'possession': mid_away += 3
    possession = max(.3,min(.7,.5+(mid_home-mid_away)/180))
    attacking = home if rng.random() < possession else away
    defending = away if attacking == home else home
    attackers = m['lineups'][attacking][1:]; defenders = m['lineups'][defending][1:]
    attacking_team = manager(s,attacking)['club']; defending_team = manager(s,defending)['club']
    attack_roles=roles_home[1:] if attacking == home else roles_away[1:]
    defence_roles=roles_away[1:] if defending == away else roles_home[1:]
    attack = strength(attackers, 'attack',attack_roles); defence = strength(defenders,'defence',defence_roles)
    if m['tactics'][attacking]['width'] != m['tactics'][defending]['width'] and m['tactics'][attacking]['width'] != 'balanced': attack += 1.5
    if m['tactics'][defending]['press'] == 'low': defence -= 1
    if m['tactics'][attacking]['style'] == 'counter': attack += 2
    if m['tactics'][defending]['press'] == 'high': defence += 2
    # Goals come from individual shots; a stronger side has better odds, not certainty.
    chance = max(.08,min(.34,.20 + (attack-defence)/250))
    if rng.random() < chance:
        shooter = rng.choice(attackers[-6:] or attackers)
        p = CATALOG[shooter]; finishing = (p.get('all_stats') or {}).get('Finishing',p.get('ovr',60))
        m['stats'][attacking]['shots'] += 1
        on_target = rng.random() < max(.22,min(.75,.37+(finishing-65)/180))
        if on_target:
            m['stats'][attacking]['on_target'] += 1
            keeper = strength([m['lineups'][defending][0]], 'keeper')
            goal = rng.random() < max(.08,min(.5,.26+(finishing-keeper)/160))
            if goal:
                m['score'][0 if attacking == home else 1] += 1; m['stats'][attacking]['goals'] += 1
                add(m,'goal',f"GOAL! {p['name']} scores for {attacking_team}.",attacking,shooter)
            else: add(m,'save',f"{p['name']} tests the goalkeeper, who makes the save.",attacking,shooter)
        else: add(m,'shot',f"{p['name']} shoots wide for {attacking_team}.",attacking,shooter)
        apply_subs(m)
    elif rng.random() < .12:
        add(m,'stoppage',f'{defending_team} wins possession. Play stops for a restart.',defending)
        apply_subs(m)
    elif m['minute'] % 10 == 0:
        add(m,'play',f'{attacking_team} builds an attack through midfield.',attacking)
    if m['minute'] >= 90:
        m['pending'] = {}; m['status'] = 'finished'
        f = next(f for f in s['fixtures'] if f['id'] == m['fixture_id'])
        if f['stage'] == 'Knockout' and m['score'][0] == m['score'][1]:
            winner = home if rng.random() < .5 else away
            f['winner'] = winner
            add(m,'penalties',f"{manager(s,winner)['club']} wins the penalty shootout.",winner)
        else: f['winner'] = home if m['score'][0] > m['score'][1] else away if m['score'][1] > m['score'][0] else None
        f.update({'status':'finished','home_goals':m['score'][0],'away_goals':m['score'][1]})
        add(m,'fulltime','Full time.')
        s.setdefault('match_history', []).append(m)
        note(s, f"Full time: {manager(s,home)['club']} {m['score'][0]}–{m['score'][1]} {manager(s,away)['club']}.", 'match')
    return True
