"""Create/reset the local 32-team demo. Never point this at a real event database."""
import argparse
import json
import os
import sqlite3
from pathlib import Path
from sqlalchemy.engine import make_url

parser = argparse.ArgumentParser(description='Create or reset the local 32-manager demo.')
parser.add_argument('--reset', action='store_true', help='Replace a recognized old or current demo in the selected SQLite database')
args = parser.parse_args()
if os.getenv('DEMO_MODE', '').lower() != 'true' or os.getenv('ENVIRONMENT', '').lower() == 'production':
    raise SystemExit('Requires DEMO_MODE=true outside production.')
url = make_url(os.getenv('DATABASE_URL', 'sqlite:///./preview.db'))
if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:' or url.query:
    raise SystemExit('The demo seed requires a local SQLite file, not a production database or URI.')
path = Path(url.database).expanduser().resolve()


def recognized_demo(s):
    managers = s.get('managers', {})
    notes = {entry.get('text') for entry in s.get('activity', []) if isinstance(entry, dict)}
    # Legacy four-team seed: require both its marker and its original manager identities.
    old = ('Demo event: data is fictional and can be reset.' in notes and
           set(managers) == {'1', '2', '3', '4'} and
           [managers[str(i)].get('name') for i in range(1, 5)] == ['Aarav', 'Zain', 'Maya', 'Rohan'])
    # Also recognize the previous 32-team seed, which predates the persistent marker.
    full = (s.get('demo_seed') == 'full-32-v1' or
            '32-manager demonstration data; no real accounts or budgets were imported.' in notes)
    full = full and set(managers) == {str(i) for i in range(1, 33)} and all(
        managers[str(i)].get('name') == f'Demo Manager {i:02d}' for i in range(1, 33))
    return old or full


existing = path.exists()
if existing:
    if not args.reset:
        raise SystemExit(f'{path} already exists. Use --reset only to replace a recognized demo.')
    # Inspect read-only first, before creating tables or modifying any existing DB.
    try:
        with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as con:
            row = con.execute('SELECT data FROM event_state WHERE id=1').fetchone()
        if not row or not recognized_demo(json.loads(row[0])):
            raise SystemExit('Refusing to reset: this database is not a recognized demo. Real event data is never reset.')
    except (sqlite3.Error, ValueError, TypeError) as exc:
        raise SystemExit(f'Refusing to reset an unrecognized SQLite database: {exc}')
else:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('xb'): pass
    except FileExistsError:
        raise SystemExit('Database was created concurrently; rerun after inspecting it.')

os.environ['DATABASE_URL'] = 'sqlite:///' + str(path)
from app import store
from scripts.demo_data import populate

store.setup()
with store.transaction() as s:
    # Recheck while holding the database write transaction before replacing anything.
    if existing and not recognized_demo(s):
        raise SystemExit('Refusing to reset: the selected event is no longer a recognized demo.')
    populate(s)
print(f'Ready: {path} now contains 32 complete demo squads and 496 fixtures.')
