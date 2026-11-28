"""One authoritative snapshot, serialized with a process lock and database row lock.

Run one application worker. Postgres row locks protect against accidental extra writers;
SQLite is for local development only. Broadcast occurs only after a successful commit.
"""
import json
import os
import threading
from contextvars import ContextVar
from contextlib import contextmanager
from sqlalchemy import create_engine, text

URL = os.getenv('DATABASE_URL', 'sqlite:///./auction.db')
if URL.startswith('postgres://'):
    URL = URL.replace('postgres://', 'postgresql+psycopg://', 1)
elif URL.startswith('postgresql://'):
    URL = URL.replace('postgresql://', 'postgresql+psycopg://', 1)
engine = create_engine(URL, pool_pre_ping=True, connect_args={'check_same_thread': False} if URL.startswith('sqlite') else {})
lock = threading.RLock()
room_context = ContextVar("room_context", default=None)


def room_store():
    from app.rooms import RoomStore
    return RoomStore(engine)


def initial():
    return {'version': 0, 'managers': {}, 'lot': None, 'sold': [], 'unsold': [], 'queue': [], 'next_at': None, 'queue_paused': False, 'queue_remaining': None, 'activity': [], 'fixtures': [], 'match': None, 'format': None, 'trades_enabled': False, 'trades': [], 'settings': {'budget': 1000, 'opening': 25, 'duration': 20, 'auto_pool': True}, 'audit': []}


def setup():
    with engine.begin() as c:
        c.execute(text('CREATE TABLE IF NOT EXISTS event_state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)'))
        c.execute(text('INSERT INTO event_state (id, data) VALUES (1, :data) ON CONFLICT (id) DO NOTHING'), {'data': json.dumps(initial())})


def read():
    code = room_context.get()
    if code:
        return room_store().public_read(code)
    with lock, engine.connect() as c:
        row = c.execute(text('SELECT data FROM event_state WHERE id=1')).scalar_one()
        return json.loads(row)

@contextmanager
def transaction():
    code = room_context.get()
    if code:
        with room_store().system_transaction(code) as state:
            yield state
        return
    with lock, engine.begin() as c:
        suffix = ' FOR UPDATE' if engine.dialect.name == 'postgresql' else ''
        state = json.loads(c.execute(text('SELECT data FROM event_state WHERE id=1' + suffix)).scalar_one())
        yield state
        state['version'] += 1
        c.execute(text('UPDATE event_state SET data=:data WHERE id=1'), {'data': json.dumps(state, separators=(',', ':'))})
