import asyncio
import os

# app.main requires demo/session configuration at import time. Keep an isolated
# in-memory default so this file can also be run without the rest of the suite.
os.environ.setdefault('DEMO_MODE', 'true')
os.environ.setdefault('SESSION_SECRET', 'test-only-match-history-secret-with-sufficient-length')
os.environ.setdefault('COOKIE_SECURE', 'false')
os.environ.setdefault('ENVIRONMENT', 'development')
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')

from app import main, simulation as sim
from app.catalog import CATALOG
from test_domain import make_match_for_changes


def context():
    state = make_match_for_changes()
    match = state['match']
    return state, match['home'], match['away'], match['lineups'][match['home']], match['lineups'][match['away']]


def report(fixture_id, home, away, score, events, lineups, **extra):
    return {'id': 'match-' + fixture_id, 'fixture_id': fixture_id, 'home': home, 'away': away,
            'score': score, 'status': 'finished', 'events': events, 'lineups': lineups,
            'stats': {home: {}, away: {}}, **extra}


def state_with_reports(state, reports):
    state['match_history'] = reports
    state['fixtures'] = [{'id': r['fixture_id'], 'round': i + 1, 'stage': 'League',
                          'home': r['home'], 'away': r['away'], 'status': 'finished',
                          'home_goals': r['score'][0], 'away_goals': r['score'][1]}
                         for i, r in enumerate(reports)]
    return state


def test_older_shot_assists_are_reconstructed_once_and_duplicate_goals_are_ignored():
    _, home, away, home_players, away_players = context()
    scorer, assister, other, away_scorer = home_players[10], home_players[8], home_players[9], away_players[10]
    events = [
        {'id': 1, 'type': 'kickoff', 'team': home},
        # spatial-1: the assister was recorded on the shot, not the goal.
        {'id': 2, 'type': 'shot', 'team': home, 'player': scorer, 'assist': assister},
        {'id': 3, 'type': 'goal', 'team': home, 'player': scorer},
        {'id': 3, 'type': 'goal', 'team': home, 'player': scorer},  # duplicate persisted event
        # legacy 0.2 format: an explicit null assist is a known zero.
        {'id': 4, 'type': 'goal', 'team': away, 'player': away_scorer, 'assist': None},
        {'id': 5, 'type': 'fulltime'},
    ]
    m = report('older', home, away, [1, 1], events,
               {home: [scorer, assister, other], away: [away_scorer]})
    scorer_totals = sim.appearance_recorded_totals(m, home, scorer)
    assert scorer_totals['goals'] == {'count': 1, 'status': 'complete', 'source': 'events', 'known_zero': False}
    assert scorer_totals['assists']['known_zero'] is True
    assister_totals = sim.appearance_recorded_totals(m, home, assister)
    assert assister_totals['goals']['known_zero'] is True
    assert assister_totals['assists']['count'] == 1 and assister_totals['assists']['status'] == 'complete'
    away_totals = sim.appearance_recorded_totals(m, away, away_scorer)
    assert away_totals['goals']['count'] == 1 and away_totals['assists']['known_zero'] is True

    # Later reports can carry the same assist on both the shot and the goal.
    later = report('later', home, away, [1, 0], [
        {'id': 1, 'type': 'shot', 'team': home, 'player': scorer, 'assist': assister},
        {'id': 2, 'type': 'goal', 'team': home, 'player': scorer, 'assist': assister},
        {'id': 3, 'type': 'fulltime'},
    ], {home: [scorer, assister], away: [away_scorer]})
    assert sim.appearance_recorded_totals(later, home, assister)['assists']['count'] == 1


def test_assist_is_not_inherited_from_unrelated_or_interrupted_shots():
    _, home, away, home_players, away_players = context()
    scorer, assister, other = home_players[10], home_players[8], home_players[9]
    unrelated = report('unrelated', home, away, [1, 0], [
        {'id': 1, 'type': 'shot', 'team': home, 'player': other, 'assist': assister},
        {'id': 2, 'type': 'goal', 'team': home, 'player': scorer},
        {'id': 3, 'type': 'fulltime'},
    ], {home: [scorer, assister, other], away: [away_players[10]]})
    totals = sim.appearance_recorded_totals(unrelated, home, assister)
    assert totals['assists'] == {'count': 0, 'status': 'unavailable', 'source': 'events', 'known_zero': False}
    interrupted = report('interrupted', home, away, [1, 0], [
        {'id': 1, 'type': 'shot', 'team': home, 'player': scorer, 'assist': assister},
        {'id': 2, 'type': 'interception', 'team': away, 'player': away_players[4]},
        {'id': 3, 'type': 'goal', 'team': home, 'player': scorer},
        {'id': 4, 'type': 'fulltime'},
    ], {home: [scorer, assister], away: [away_players[4], away_players[10]]})
    assert sim.appearance_recorded_totals(interrupted, home, assister)['assists']['status'] == 'unavailable'
    # A new pass or carry after the shot starts a different possession; its
    # earlier shot credit must not be attached to this goal.
    for break_kind in ('pass', 'carry'):
        new_possession = report(break_kind, home, away, [1, 0], [
            {'id': 1, 'type': 'shot', 'team': home, 'player': scorer, 'assist': assister},
            {'id': 2, 'type': break_kind, 'team': home, 'player': other},
            {'id': 3, 'type': 'goal', 'team': home, 'player': scorer},
            {'id': 4, 'type': 'fulltime'},
        ], {home: [scorer, assister, other], away: [away_players[10]]})
        totals = sim.appearance_recorded_totals(new_possession, home, assister)
        assert totals['assists'] == {'count': 0, 'status': 'unavailable', 'source': 'events', 'known_zero': False}


def test_known_zero_partial_ledger_and_no_record_are_distinct():
    _, home, away, home_players, away_players = context()
    scorer, assister, bystander = home_players[10], home_players[8], home_players[2]
    explicit_zero = report('zero', home, away, [1, 0], [
        {'id': 1, 'type': 'goal', 'team': home, 'player': scorer, 'assist': None},
        {'id': 2, 'type': 'fulltime'},
    ], {home: home_players[:11], away: away_players[:11]})
    zero = sim.appearance_recorded_totals(explicit_zero, home, bystander)
    assert zero['goals']['known_zero'] and zero['assists']['known_zero']
    assert zero['goals']['status'] == zero['assists']['status'] == 'complete'

    truncated = report('truncated', home, away, [1, 0], [{'id': 1, 'type': 'kickoff'}],
                       {home: home_players[:11], away: away_players[:11]})
    unknown = sim.appearance_recorded_totals(truncated, home, bystander)
    assert unknown['goals']['status'] == unknown['assists']['status'] == 'unavailable'
    assert unknown['goals']['count'] == unknown['assists']['count'] == 0
    assert not unknown['goals']['known_zero'] and not unknown['assists']['known_zero']

    partial_row = {'player': assister, 'rating': 6.0, 'events': {'assists': 2}}
    partial = sim.appearance_recorded_totals(truncated, home, assister, partial_row)
    assert partial['goals']['status'] == 'unavailable'
    assert partial['assists']['count'] == 2 and partial['assists']['status'] == 'recorded'


def test_model2_performance_row_is_complete_without_a_rating_row(monkeypatch):
    state, home, away, home_players, away_players = context()
    scorer, assister = home_players[10], home_players[8]
    m = report('model2', home, away, [2, 0], [
        {'id': 1, 'type': 'goal', 'team': home, 'player': scorer, 'assist': assister},
        {'id': 2, 'type': 'fulltime'},
    ], {home: home_players[:11], away: away_players[:11]},
        performance_model=2, performance={home: {scorer: {'starter': True, 'goals': 2, 'assists': 1}}})
    totals = sim.appearance_recorded_totals(m, home, scorer, None)
    assert totals['goals']['count'] == 2 and totals['assists']['count'] == 1
    assert totals['goals']['status'] == totals['assists']['status'] == 'complete'
    state_with_reports(state, [m]); monkeypatch.setattr(main.store, 'read', lambda: state)
    history = asyncio.run(main.player_match_history(scorer))
    assert len(history) == 1 and history[0]['rating'] is None
    assert history[0]['starter'] is True and history[0]['recorded'] == totals


def test_player_history_api_handles_mixed_old_new_home_away_and_no_history(monkeypatch):
    state, home, away, home_players, away_players = context()
    subject, assister, other = away_players[10], away_players[8], home_players[10]
    used = set(home_players + away_players)
    unused = next(pid for pid in CATALOG if pid not in used)
    old = report('old', home, away, [1, 1], [
        {'id': 1, 'type': 'shot', 'team': away, 'player': subject, 'assist': assister},
        {'id': 2, 'type': 'goal', 'team': away, 'player': subject},
        {'id': 3, 'type': 'goal', 'team': home, 'player': other, 'assist': None},
        {'id': 4, 'type': 'fulltime'},
    ], {home: [other], away: [subject, assister]})
    new = report('new', away, home, [2, 0], [{'id': 1, 'type': 'fulltime'}],
                 {away: [subject, assister], home: [other]}, performance_model=2,
                 ratings={away: [{'player': subject, 'starter': True, 'rating': 8.0,
                                  'events': {'starter': True, 'goals': 1, 'assists': 1}}]})
    legacy = report('legacy', home, away, [1, 0], [
        {'id': 1, 'type': 'goal', 'team': home, 'player': other, 'assist': None},
        {'id': 2, 'type': 'fulltime'},
    ], {home: [subject, assister, other], away: []})
    state_with_reports(state, [old, new, legacy]); monkeypatch.setattr(main.store, 'read', lambda: state)
    history = asyncio.run(main.player_match_history(subject))
    assert [x['fixture_id'] for x in history] == ['legacy', 'new', 'old']
    assert history[0]['rating'] is None and history[0]['team'] == home
    assert history[0]['recorded']['goals']['known_zero'] is True
    assert history[1]['team'] == away and history[1]['rating']['rating'] == 8.0
    assert history[1]['recorded']['goals']['count'] == 1
    assert history[1]['recorded']['assists']['count'] == 1
    assert history[2]['team'] == away and history[2]['rating'] is None
    assert history[2]['recorded']['goals']['count'] == 1
    assert history[2]['recorded']['goals']['status'] == 'complete'
    assert sum(x['recorded']['goals']['count'] for x in history) == 2
    assert sum(x['recorded']['assists']['count'] for x in history) == 1
    assister_history = asyncio.run(main.player_match_history(assister))
    assert len(assister_history) == 3
    assert sum(x['recorded']['assists']['count'] for x in assister_history) == 1
    assert asyncio.run(main.player_match_history(unused)) == []
