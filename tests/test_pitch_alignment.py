import copy
import json
import re
from pathlib import Path

import numpy as np
import pytest

from app import spatial
from app.vendor.betterball import pitch
from test_creative_attacks import open_play


@pytest.mark.parametrize('team,period', [(0, 1), (1, 1), (0, 2), (1, 2)])
@pytest.mark.parametrize('point,penalty', [
    ((88.4, 34.), False), ((88.5, 34.), True), ((88.6, 34.), True),
    ((95., 13.75), False), ((95., 13.85), True), ((95., 13.95), True),
    ((95., 54.25), False), ((95., 54.15), True), ((95., 54.05), True),
])
def test_actual_foul_on_both_ends_and_halves_matches_box_lines(team, period, point, penalty):
    _, e = open_play(team, period)
    attacker = 10 if team == 0 else 21
    defender = 12 if team == 0 else 1
    e.pos[:] = e.raw(np.array([40., 3.]), team)
    e.pos[attacker] = e.raw(np.array(point), team)
    e.pos[defender] = e.raw(np.array([point[0]-.3, point[1]]), team)
    e.s.owner = attacker; e.s.poss_team = team; e.s.mode = 'owned'; e.s.dead_kind = None
    e.s.ball = e.pos[attacker].copy()
    e.rng = np.random.default_rng(34)  # the first foul draw triggers inside or outside
    e.check_pressure_and_tackles()
    foul = next(event for event in e.events if event['type'] == 'foul')
    assert foul['penalty'] is penalty
    assert e.restart_info['kind'] == ('penalty' if penalty else 'free_kick')
    assert np.allclose(e.att(np.array(foul['start']), team), point, atol=.01)


def test_live_renderer_dimensions_match_simulation_constants():
    source = (Path(__file__).resolve().parents[1] / 'static/app.js').read_text(encoding='utf8')
    text = re.search(r'const LIVE_PITCH=(\{[^}]+\})', source).group(1)
    values = {k: float(v) for k, v in re.findall(r'(\w+):([\d.]+)', text)}
    assert values['length'] == pitch.LENGTH and values['width'] == pitch.WIDTH
    assert values['penaltyDepth'] == pitch.PENALTY_AREA_DEPTH
    assert values['penaltyWidth'] == pitch.PENALTY_AREA_WIDTH
    assert values['goalAreaDepth'] == 5.5 and values['goalAreaWidth'] == 18.32
    assert values['penaltyMark'] == 11 and values['centreRadius'] == 9.15


def test_older_engine_keeps_its_decisions_and_new_engine_roundtrips():
    s, e = open_play(); m = s['match']
    assert m['engine_version'] == 'spatial-17' and type(e) is spatial.IndividualTacticsMatchEngine
    old = copy.deepcopy(m); spatial.initialize(old, version='spatial-14')
    before = spatial._restore(old)
    assert type(before) is spatial.SteadyPassingMatchEngine
    assert before._shot_distance_adjustment(30) == 0
    assert not before._penalty_area(np.array([88.5, 34.]))
    restored = spatial._restore(json.loads(json.dumps(m)))
    assert type(restored) is spatial.IndividualTacticsMatchEngine
    assert restored._penalty_area(np.array([88.5, 34.]))
    assert restored._penalty_spot_x() == 94. and before._penalty_spot_x() == 94.03


def test_long_range_shooting_is_less_common_but_not_forbidden():
    counts = {}
    for version in ('spatial-14', 'spatial-15'):
        s, _ = open_play(); m = s['match']; spatial.initialize(m, version=version); e = spatial._restore(m)
        e.kick_plan=None; e.kickoff_passes=0; e.setpiece=None; e.s.t=50.
        shooter = 10
        e.pos[11:] = [[102,34],[98,8],[98,20],[98,48],[98,60],[95,10],[95,23],[95,45],[95,58],[96,30],[96,39]]
        e.s.owner=shooter; e.s.mode='owned'; e.s.poss_team=0; e.s.dead_kind=None; e.face[shooter]=0
        results=[]; e.pass_ball=lambda *args, **kwargs: results.append('pass'); e.shoot=lambda i: results.append('shot')
        for x in (75., 89.):
            shots=0
            for seed in range(500):
                e.pos[shooter]=[x,34.]; e.s.ball=e.pos[shooter].copy(); e.rng=np.random.default_rng(seed)
                e.s.decide_at=0; results.clear(); e.decide(); shots+=bool(results and results[0]=='shot')
            counts[version,x]=shots
    assert 0 < counts['spatial-15',75.] < counts['spatial-14',75.]
    assert counts['spatial-15',89.] == counts['spatial-14',89.]
    assert counts['spatial-15',75.] < counts['spatial-15',89.]
