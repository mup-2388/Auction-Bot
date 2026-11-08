"""Create a NEW isolated 32-team groups-to-knockout demonstration database.

Usage: DEMO_MODE=true python -m scripts.seed_groups_demo --db ./groups-demo.db
The file must not exist. Existing databases and real event data are untouched.
"""
import argparse
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

parser = argparse.ArgumentParser(description='Create a new 32-team groups and knockout tactics demo.')
parser.add_argument('--db', required=True, help='Path to a NEW local SQLite file; must not already exist')
args = parser.parse_args()
if os.environ.get('DEMO_MODE', '').lower() != 'true' or os.environ.get('ENVIRONMENT', '').lower() == 'production':
    raise SystemExit('Requires DEMO_MODE=true outside production; never use for a real event.')
path = Path(args.db).expanduser().resolve()
# SQLAlchemy interprets '?' as a URL query delimiter, potentially opening a
# different file from the one exclusively reserved below. Reject it outright.
if '?' in str(path):
    raise SystemExit('Database path cannot contain ?; choose a different filename.')
path.parent.mkdir(parents=True, exist_ok=True)
try:
    with path.open('xb'):
        pass
except FileExistsError:
    raise SystemExit(f'Refusing to overwrite existing file: {path}')
os.environ['DATABASE_URL'] = 'sqlite:///' + str(path)
from app import store
from scripts.tactical_demo_data import populate_varied

store.setup()
with store.transaction() as state:
    populate_varied(state, mode='groups')
print(f'Created {path}: 32 complete squads, 14 formations, 32 tactic presets, 8 groups and 48 group fixtures.')
print('Complete the group matches, then use Event Control → Advance knockout round to draw the round of 16; later knockout rounds advance automatically.')
