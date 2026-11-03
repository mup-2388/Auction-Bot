"""Regression checks for the versioned, physical kickoff recovery behavior."""
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from app.vendor.betterball.sim.engine import DT, Flight
from test_domain import make_match_for_changes


def engine(seed=0, team=0, period=1, version='spatial-11'):
    state = make_match_for_changes()
    match = state['match']
    match['seed'] = seed
    spatial.initialize(match, version=version)
    e = spatial._restore(match)
    e.attack_dir = [1, -1] if period == 1 else [-1, 1]
    e.s.period = period
    if team != 0 or period != 1:
        e.kickoff(team)
    return state, e


@pytest.mark.parametrize('team,period', [(0, 1), (1, 1), (0, 2), (1, 2)])
def test_only_nearest_eligible_outfield_player_chases_loose_kickoff(team, period):
    _, e = engine(team=team, period=period)
    idx = np.flatnonzero(e.team == team)
    e.pos[idx] = [10., 10.]
    field = [int(i) for i in idx if not e.is_gk[i]]
    blocked, dismissed, chaser = field[:3]
    e.s.ball = np.array([50., 34.]); e.s.ball_v = np.zeros(2)
    e.pos[blocked] = [50.1, 34.]; e.pos[dismissed] = [50.5, 34.]; e.pos[chaser] = [52., 34.]
    e.s.mode = 'loose'; e.s.owner = None; e.s.flight = None
    e.s.no_touch = {blocked: e.s.t + 5}; e.dismissed_ids.add(e.ids[dismissed])
    idx, target, cap = e.team_targets(team)
    k = list(idx).index(chaser)
    assert np.allclose(target[k], e.s.ball) and cap[k] == e.pace[chaser]
    assert cap[list(idx).index(dismissed)] == 0
    assert sum(np.allclose(t, e.s.ball) and cap[j] > 0 for j, t in enumerate(target)) == 1
    assert e.s.mode == 'loose' and e.s.owner is None  # selecting a target does not grant possession


@pytest.mark.parametrize('team,period', [(0, 1), (1, 1), (0, 2), (1, 2)])
def test_receiver_tracks_ball_only_after_it_passes_the_aim(team, period):
    _, e = engine(team=team, period=period)
    recipient = int(next(i for i in np.flatnonzero(e.team == team) if not e.is_gk[i] and i != e.s.owner))
    start = e.raw(np.array([52.5, 34.]), team)
    aim = e.raw(np.array([40., 50.]), team)
    e.s.flight = Flight(e.s.owner, recipient, aim, False, start, 10., {'type':'pass','outcome':None}, kind='pass')
    e.s.mode = 'flight'; e.s.owner = None
    e.s.ball = start + .9 * (aim - start)
    idx, targets, _ = e.team_targets(team); k = list(idx).index(recipient)
    assert np.allclose(targets[k], aim)
    e.s.ball = start + 1.2 * (aim - start)
    idx, targets, caps = e.team_targets(team); k = list(idx).index(recipient)
    assert np.allclose(targets[k], e.s.ball) and caps[k] == e.pace[recipient]
    assert e.s.flight.event['outcome'] is None


@pytest.mark.parametrize('seed', [0, 24])
def test_reproduced_wide_pass_recovers_without_waiting_for_protection_timeout(seed):
    _, e = engine(seed=seed)
    assert e.kick_plan['variant'] == 'wide'
    loose = 0.; max_loose = 0.; saw_loose = False
    for _ in range(360):
        before = e.pos.copy()
        e.move_players(); e.step_ball(); e.s.t += DT
        # Recovery follows normal player movement; no one is teleported to the ball.
        assert np.max(np.linalg.norm(e.pos - before, axis=1)) <= np.max(e.pace) * DT + 1e-8
        if e.s.mode == 'loose':
            saw_loose = True; loose += DT; max_loose = max(max_loose, loose)
        else:
            loose = 0.
        if saw_loose and e.s.mode != 'loose': break
    assert saw_loose and max_loose < 4  # model seconds; old spatial-10 stalled ~30 seconds
    assert e.s.t < e.kickoff_until


def test_version_routing_and_save_restore_are_deterministic():
    old, e10 = engine(seed=0, version='spatial-10')
    state, e11 = engine(seed=0)
    assert type(e10) is spatial.FinishingMatchEngine
    assert type(e11) is spatial.KickoffRecoveryMatchEngine
    # Persist during a missed kickoff, then compare continuous and JSON-restored progression.
    for _ in range(58):
        e11.move_players(); e11.step_ball(); e11.s.t += DT
    assert e11.s.mode == 'loose'
    state['match']['spatial_private'] = spatial._serialize(e11, 58)
    copy = json.loads(json.dumps(state))
    for _ in range(4):
        sim.step(state); sim.step(copy)
    assert state['match']['spatial_private'] == copy['match']['spatial_private']
    assert state['match']['world'] == copy['match']['world']
    assert type(spatial._restore(old['match'])) is spatial.FinishingMatchEngine


def test_recovery_target_across_all_formations_and_kickoff_variants():
    from app.formations import FORMATIONS
    state = make_match_for_changes(); m = state['match']
    variants = set()
    for seed, formation in enumerate(FORMATIONS):
        for uid in (m['home'], m['away']): m['formations'][uid] = formation
        m['seed'] = seed; spatial.initialize(m)
        e = spatial._restore(m); variants.add(e.kick_plan['variant'])
        e.s.mode = 'loose'; e.s.owner = None; e.s.flight = None
        e.s.ball = np.array([48., 37.]); e.s.no_touch = {}
        idx, target, cap = e.team_targets(0)
        eligible = [int(i) for i in idx if not e.is_gk[i]]
        nearest = min(eligible, key=lambda i: np.linalg.norm(e.pos[i] - e.s.ball))
        k = list(idx).index(nearest)
        assert np.allclose(target[k], e.s.ball) and cap[k] == e.pace[nearest]
    assert {'short', 'wide', 'keeper', 'through'} <= variants


def test_scheduler_uses_spatial_elapsed_time_for_new_engine(monkeypatch):
    import asyncio
    from contextlib import contextmanager
    from app import main

    s, _ = engine()
    m = s['match']; m.update(last_tick=99., speed=2, elapsed=.25)
    s.update(lot=None, next_at=None)
    monkeypatch.setattr(main, 'storage_failed_at', None)
    monkeypatch.setattr(main.time, 'time', lambda: 100.)
    monkeypatch.setattr(main.store, 'read', lambda: s)
    @contextmanager
    def transaction():
        yield s
    monkeypatch.setattr(main.store, 'transaction', transaction)
    calls = []
    monkeypatch.setattr(spatial, 'advance', lambda state, elapsed: calls.append(elapsed))
    broadcasts = []
    async def broadcast(**kwargs): broadcasts.append(kwargs)
    monkeypatch.setattr(main, 'broadcast', broadcast)
    count = 0
    async def one_tick(_):
        nonlocal count
        count += 1
        if count > 1: raise asyncio.CancelledError
    monkeypatch.setattr(main.asyncio, 'sleep', one_tick)
    async def run():
        with pytest.raises(asyncio.CancelledError): await main.scheduler()
    asyncio.run(run())
    assert calls == [2.25]
    assert broadcasts == [{'match_only': True}]
    assert m['last_tick'] == 100. and m['elapsed'] == 0


def test_old_engine_keeps_the_recorded_seed_zero_trajectory():
    _, e = engine(seed=0, version='spatial-10')
    longest = streak = 0.
    for _ in range(360):
        e.move_players(); e.step_ball(); e.s.t += DT
        if e.s.mode == 'loose':
            streak += DT; longest = max(longest, streak)
        else:
            streak = 0.
    # Versioning deliberately preserves even the old stall in an in-progress match.
    assert 30.0 < longest < 30.5
