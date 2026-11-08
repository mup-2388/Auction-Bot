import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

from app import domain, tactics
from app.formations import FORMATIONS

ROOT = Path(__file__).resolve().parents[1]


def run_seed(path, **env):
    return subprocess.run([sys.executable, '-m', 'scripts.seed_groups_demo', '--db', str(path)],
                          cwd=ROOT, env={**os.environ, 'DEMO_MODE':'true', 'ENVIRONMENT':'development', **env},
                          text=True, capture_output=True)


def test_groups_demo_has_varied_valid_squads_and_advances(tmp_path):
    db=tmp_path/'groups-demo.db'
    result=run_seed(db)
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db) as connection:
        state=json.loads(connection.execute('SELECT data FROM event_state WHERE id=1').fetchone()[0])
    assert state['demo_seed']=='groups-32-tactics-v1' and state['format']=='groups'
    managers=list(state['managers'].values())
    assert len(managers)==32
    assert set(m['formation'] for m in managers)==set(FORMATIONS)
    assert len({json.dumps(m['tactics'],sort_keys=True) for m in managers})==32
    assert len({tuple(m['lineup']) for m in managers})==32
    assert len({p for m in managers for p in m['players']})==32*16
    for manager in managers:
        assert len(manager['players'])==16 and len(set(manager['lineup']))==11
        assert set(manager['lineup']) <= set(manager['players'])
        assert sum(domain.is_gk(p) for p in manager['players'])>=2
        assert domain.is_gk(manager['lineup'][0])
        assert tactics.validate(manager['tactics'])==manager['tactics']
    fixtures=state['fixtures']
    assert len(fixtures)==48 and set(f['round'] for f in fixtures)=={1,2,3}
    assert Counter(f['group'] for f in fixtures)=={chr(65+i):6 for i in range(8)}
    assert all(f['stage']=='Group' and f['status']=='scheduled' for f in fixtures)
    for group in 'ABCDEFGH':
        fs=[f for f in fixtures if f['group']==group]
        teams={f[side] for f in fs for side in ('home','away')}
        assert len(teams)==4 and len({frozenset((f['home'],f['away'])) for f in fs})==6
        assert all(sum(uid in (f['home'],f['away']) for f in fs)==3 for uid in teams)
    for f in fixtures:
        f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    domain.advance(state)
    knockout=[f for f in state['fixtures'] if f['stage']=='Knockout']
    assert len(knockout)==8 and all(f['round']==4 and f['status']=='scheduled' for f in knockout)
    assert len({f[side] for f in knockout for side in ('home','away')})==16
    # Later rounds pair the preceding winners in fixture order. The browser's
    # mirrored connectors must follow this actual progression, not redraw it.
    previous=knockout
    for round_no in (5,6,7):
        for f in previous:
            f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
        expected=[(previous[i]['winner'],previous[i+1]['winner']) for i in range(0,len(previous),2)]
        domain.advance(state)
        current=[f for f in state['fixtures'] if f['stage']=='Knockout' and f['round']==round_no]
        assert [(f['home'],f['away']) for f in current]==expected
        previous=current
    assert len(previous)==1  # final


def test_groups_seed_refuses_existing_file_and_production(tmp_path):
    existing=tmp_path/'important.db';existing.write_bytes(b'do not modify')
    result=run_seed(existing)
    assert result.returncode!=0 and existing.read_bytes()==b'do not modify'
    forbidden=tmp_path/'production.db'
    assert run_seed(forbidden,ENVIRONMENT='production').returncode!=0 and not forbidden.exists()
    assert run_seed(forbidden,DEMO_MODE='false').returncode!=0 and not forbidden.exists()
    # A URL query delimiter must never redirect writes to another existing DB.
    redirected=tmp_path/'important.db?ignored'; result=run_seed(redirected)
    assert result.returncode!=0 and not redirected.exists() and existing.read_bytes()==b'do not modify'
