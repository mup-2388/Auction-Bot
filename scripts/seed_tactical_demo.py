"""Create a NEW isolated varied-tactics 32-manager demo database. Never overwrites an existing file.

Usage: DEMO_MODE=true python -m scripts.seed_tactical_demo --db ./tactics-demo.db
Then:  DATABASE_URL=sqlite:///./tactics-demo.db DEMO_MODE=true ADMIN_IDS=1 uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import argparse
import os
from pathlib import Path

parser=argparse.ArgumentParser(description='Create a new throwaway 32-manager, varied-tactics demo.')
parser.add_argument('--db', required=True, help='New local SQLite database path; must not already exist')
args=parser.parse_args()
if os.environ.get('DEMO_MODE','').lower()!='true' or os.environ.get('ENVIRONMENT','').lower()=='production': raise SystemExit('Requires DEMO_MODE=true; never use on a production event.')
path=Path(args.db).expanduser().resolve()
# Atomically reserve a fresh file, even if another seed command is running.
path.parent.mkdir(parents=True,exist_ok=True)
try:
    with path.open('xb'): pass
except FileExistsError:
    raise SystemExit(f'Refusing to overwrite existing file: {path}')
os.environ['DATABASE_URL']='sqlite:///'+str(path)
from app import store
from scripts.tactical_demo_data import populate_varied

store.setup()
with store.transaction() as s:
    populate_varied(s)
print(f'Created {path}: 32 varied formations/tactics squads and 496 league fixtures. Start with DEMO_MODE=true and ADMIN_IDS=1.')
