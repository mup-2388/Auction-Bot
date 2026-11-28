"""Room-scoped persistence primitives, independent of the legacy single event.

Never expose member token hashes in API responses. A room's invitation code
is not an organizer credential.
"""
import hashlib
import json
import secrets
import threading
import time
import uuid
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import store


_PROCESS_LOCK = threading.RLock()


class RoomError(ValueError):
    pass


class RoomNotFound(RoomError):
    pass


class RoomUnauthorized(RoomError):
    pass


def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _valid_code(code):
    return isinstance(code, str) and len(code) == 20 and all(c in '0123456789abcdef' for c in code)


def _valid_token(token):
    return isinstance(token, str) and 32 <= len(token) <= 128


def _name(value):
    if not isinstance(value, str):
        raise RoomError('Enter a name.')
    name = value.strip()
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise RoomError('Enter a name between 1 and 80 characters.')
    return name


def _add_manager(state, uid, name):
    state['managers'][uid] = {
        'id': uid, 'name': name, 'club': '', 'budget': state['settings']['budget'],
        'players': [], 'formation': '4-3-3', 'lineup': [],
        'tactics': {'style': 'balanced', 'press': 'balanced', 'width': 'balanced'},
        'watchlist': [],
    }


class RoomStore:
    """Database-backed room state with separate, hashed member credentials.

    A process-wide lock serializes SQLite writes; PostgreSQL additionally takes
    a row lock. This is a foundation for the existing single-worker server, not
    a claim of horizontally scalable or unlimited-capacity hosting.
    """
    def __init__(self, engine):
        self.engine = engine
        self.lock = _PROCESS_LOCK

    def setup(self):
        with self.engine.begin() as conn:
            conn.execute(text('CREATE TABLE IF NOT EXISTS room_states (code VARCHAR(20) PRIMARY KEY, owner_id VARCHAR(32) NOT NULL, data TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL)'))
            conn.execute(text('CREATE TABLE IF NOT EXISTS room_members (room_code VARCHAR(20) NOT NULL REFERENCES room_states(code), member_id VARCHAR(32) NOT NULL, token_hash VARCHAR(64) NOT NULL, PRIMARY KEY (room_code, member_id), UNIQUE (room_code, token_hash))'))

    def _row(self, conn, code, lock=False):
        if not _valid_code(code):
            raise RoomNotFound('Room not found.')
        suffix = ' FOR UPDATE' if lock and conn.dialect.name == 'postgresql' else ''
        row = conn.execute(text('SELECT owner_id, data FROM room_states WHERE code=:code' + suffix), {'code': code}).first()
        if not row:
            raise RoomNotFound('Room not found.')
        return row

    def _member(self, conn, code, token):
        if not _valid_token(token):
            raise RoomUnauthorized('Room membership required.')
        row = conn.execute(text('SELECT member_id FROM room_members WHERE room_code=:code AND token_hash=:digest'),
                           {'code': code, 'digest': _digest(token)}).first()
        if not row:
            raise RoomUnauthorized('Room membership required.')
        return row[0]

    def create(self, creator_name):
        name = _name(creator_name)
        code, uid, token = secrets.token_hex(10), uuid.uuid4().hex, secrets.token_urlsafe(32)
        state = store.initial()
        state['room_pool'] = {'kind': 'all_time'}
        _add_manager(state, uid, name)
        with self.lock, self.engine.begin() as conn:
            try:
                conn.execute(text('INSERT INTO room_states (code, owner_id, data, created_at) VALUES (:code, :uid, :data, :now)'),
                             {'code': code, 'uid': uid, 'data': json.dumps(state, separators=(',', ':')), 'now': time.time()})
                conn.execute(text('INSERT INTO room_members (room_code, member_id, token_hash) VALUES (:code, :uid, :digest)'),
                             {'code': code, 'uid': uid, 'digest': _digest(token)})
            except IntegrityError as exc:
                raise RoomError('Could not create room. Try again.') from exc
        return {'code': code, 'member_id': uid, 'token': token}

    def join(self, code, name):
        name = _name(name)
        uid, token = uuid.uuid4().hex, secrets.token_urlsafe(32)
        with self.lock, self.engine.begin() as conn:
            row = self._row(conn, code, lock=True)
            state = json.loads(row.data)
            if state.get('lot') or state.get('sold') or state.get('fixtures'):
                raise RoomError('Registration is closed after the auction or competition starts.')
            _add_manager(state, uid, name)
            state['version'] += 1
            conn.execute(text('INSERT INTO room_members (room_code, member_id, token_hash) VALUES (:code, :uid, :digest)'),
                         {'code': code, 'uid': uid, 'digest': _digest(token)})
            conn.execute(text('UPDATE room_states SET data=:data WHERE code=:code'),
                         {'code': code, 'data': json.dumps(state, separators=(',', ':'))})
        return {'code': code, 'member_id': uid, 'token': token}

    def identity(self, code, token):
        with self.engine.connect() as conn:
            row = self._row(conn, code)
            uid = self._member(conn, code, token)
            return {'member_id': uid, 'is_owner': uid == row.owner_id}

    def read(self, code, token):
        with self.engine.connect() as conn:
            row = self._row(conn, code)
            uid = self._member(conn, code, token)
            return json.loads(row.data), {'member_id': uid, 'is_owner': uid == row.owner_id}

    @contextmanager
    def transaction(self, code, token, owner_only=False):
        with self.lock, self.engine.begin() as conn:
            row = self._row(conn, code, lock=True)
            uid = self._member(conn, code, token)
            if owner_only and uid != row.owner_id:
                raise RoomUnauthorized('Organizer access required.')
            state = json.loads(row.data)
            yield state, uid
            state['version'] += 1
            conn.execute(text('UPDATE room_states SET data=:data WHERE code=:code'),
                         {'code': code, 'data': json.dumps(state, separators=(',', ':'))})

    def codes(self):
        with self.engine.connect() as conn:
            return list(conn.execute(text('SELECT code FROM room_states')).scalars())

    def public_read(self, code):
        with self.engine.connect() as conn:
            return json.loads(self._row(conn, code).data)

    @contextmanager
    def system_transaction(self, code):
        # Only server code uses this; external writes must authenticate first.
        with self.lock, self.engine.begin() as conn:
            row = self._row(conn, code, lock=True)
            state = json.loads(row.data)
            yield state
            state['version'] += 1
            conn.execute(text('UPDATE room_states SET data=:data WHERE code=:code'),
                         {'code': code, 'data': json.dumps(state, separators=(',', ':'))})
