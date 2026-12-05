import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path


CHANNELS = ('catalog', 'dictionary', 'policy', 'signals')


class Fault(ValueError):
    def __init__(self, reason, message, status=422):
        super().__init__(message)
        self.reason = reason
        self.status = status


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    except (ValueError, TypeError) as error:
        raise Fault('BAD_JSON', '数据包含不可序列化的值') from error


def fingerprint(value):
    return sha256(canonical(value).encode('utf-8')).hexdigest()


def integer(value, name, low=0, high=2**40):
    if type(value) is not int or not low <= value <= high:
        raise Fault('BAD_FIELD', f'{name} 必须是 {low} 至 {high} 之间的整数')
    return value


def string(value, name, size=120, empty=False):
    if not isinstance(value, str) or len(value) > size or (not empty and not value.strip()):
        raise Fault('BAD_FIELD', f'{name} 文本长度无效')
    return value.strip()


def record(value):
    if not isinstance(value, dict):
        raise Fault('BAD_RECORD', '应提供 JSON 对象')
    return value


def sequence(value, name, maximum=400):
    if not isinstance(value, list) or len(value) > maximum:
        raise Fault('BAD_FIELD', f'{name} 应为最多 {maximum} 项的列表')
    return value


@dataclass(frozen=True, slots=True)
class Edition:
    channel: str
    revision: int
    effective: int
    digest: str
    data: dict

    def stamp(self):
        return {'revision': self.revision, 'effective': self.effective, 'digest': self.digest}


@dataclass(frozen=True, slots=True)
class Projection:
    data: dict
    accepted: tuple[str, ...]
    rejected: tuple[dict, ...]

    def line_items(self):
        return {'accepted': list(self.accepted), 'rejected': list(self.rejected)}


def amend_rows(current, operations, decode, *, tombstones=frozenset(), remove=True):
    rows, accepted, rejected, touched = dict(current), [], [], set()
    for number, value in enumerate(sequence(operations, 'operations'), 1):
        key = None
        try:
            row = record(value)
            key = string(row.get('key'), 'key', 72)
            if key in touched:
                raise Fault('DUPLICATE_KEY', '本次变更已处理该标识')
            operation = row.get('op', 'upsert')
            if operation == 'retire' and remove:
                if key not in rows:
                    raise Fault('MISSING_KEY', '无法撤下不存在的条目')
                del rows[key]
            elif operation == 'upsert':
                if key in tombstones:
                    raise Fault('RETIRED_KEY', '标识已经撤销，重新签发请使用新标识')
                rows[key] = decode(key, row, rows.get(key))
            else:
                raise Fault('BAD_OPERATION', '操作不适用于此登记册')
        except Fault as error:
            rejected.append({'line': number, 'key': key, 'reason': error.reason, 'message': str(error)})
        else:
            accepted.append(key)
            touched.add(key)
    return rows, tuple(accepted), tuple(rejected)


SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    channel TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision > 0),
    effective INTEGER NOT NULL CHECK(effective >= 0),
    digest TEXT NOT NULL,
    body TEXT NOT NULL,
    origin TEXT NOT NULL,
    parent_revision INTEGER,
    PRIMARY KEY(channel, revision),
    UNIQUE(channel, effective)
);
CREATE TABLE IF NOT EXISTS drafts (
    ticket TEXT PRIMARY KEY,
    channel TEXT NOT NULL,
    base_revision INTEGER NOT NULL,
    requested TEXT NOT NULL,
    candidate TEXT NOT NULL,
    line_items TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('staged','cancelled','released')),
    release_revision INTEGER
);
CREATE TABLE IF NOT EXISTS operations (
    ticket TEXT PRIMARY KEY,
    requested TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY,
    audience TEXT NOT NULL,
    requested TEXT NOT NULL,
    live_fingerprint TEXT NOT NULL,
    body TEXT NOT NULL,
    issued INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS effective_edition ON editions(channel, effective DESC);
'''


class Database:
    def __init__(self, filename):
        self.filename = Path(filename)
        self.filename.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction(write=False) as db:
            db.connection.execute('PRAGMA journal_mode=WAL')
            db.connection.executescript(SCHEMA)

    @contextmanager
    def transaction(self, *, write=False, read=False):
        connection = sqlite3.connect(self.filename, isolation_level=None, timeout=5)
        connection.row_factory = sqlite3.Row
        try:
            if write or read:
                connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield Ledger(connection)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


class Ledger:
    def __init__(self, connection):
        self.connection = connection

    def edition(self, channel, *, at=None, revision=None):
        values = [channel]
        filters = ['channel=?']
        if at is not None:
            filters.append('effective<=?')
            values.append(at)
        if revision is not None:
            filters.append('revision=?')
            values.append(revision)
        query = f"SELECT * FROM editions WHERE {' AND '.join(filters)} ORDER BY revision DESC LIMIT 1"
        row = self.connection.execute(query, values).fetchone()
        return Edition(channel, row['revision'], row['effective'], row['digest'], json.loads(row['body'])) if row else None

    def require_base(self, channel, expected):
        head = self.edition(channel)
        latest = head.revision if head else 0
        if latest != expected:
            raise Fault('REVISION_CONFLICT', f'{channel} 最新世代为 {latest}', 409)
        return head

    def append(self, channel, expected, effective, data, origin, *, parent=None):
        latest = self.require_base(channel, expected)
        if latest and effective <= latest.effective:
            raise Fault('EFFECTIVE_ORDER', '新版本生效时刻须晚于当前登记的版本', 409)
        digest = fingerprint(data)
        self.connection.execute('INSERT INTO editions VALUES (?,?,?,?,?,?,?)',
                                (channel, expected + 1, effective, digest, canonical(data), origin, parent or expected or None))
        return Edition(channel, expected + 1, effective, digest, data)

    def draft(self, ticket):
        return self.connection.execute('SELECT * FROM drafts WHERE ticket=?', (ticket,)).fetchone()

    def put_draft(self, ticket, channel, base, digest, projection):
        self.connection.execute('INSERT INTO drafts VALUES (?,?,?,?,?,?,?,NULL)',
                                (ticket, channel, base, digest, canonical(projection.data), canonical(projection.line_items()), 'staged'))

    def transition(self, ticket, state, revision=None):
        self.connection.execute("UPDATE drafts SET state=?,release_revision=? WHERE ticket=? AND state='staged'",
                                (state, revision, ticket))

    def replay(self, ticket, requested):
        row = self.connection.execute('SELECT requested,result FROM operations WHERE ticket=?', (ticket,)).fetchone()
        if row is None:
            return None
        if row['requested'] != requested:
            raise Fault('TICKET_CONFLICT', '单据号已用于另一项操作', 409)
        return json.loads(row['result'])

    def operation(self, ticket, requested, result):
        self.connection.execute('INSERT INTO operations VALUES (?,?,?)', (ticket, requested, canonical(result)))

    def chronology(self, channel, limit=20):
        query = ('SELECT revision,effective,digest,origin,parent_revision FROM editions '
                 'WHERE channel=? ORDER BY revision DESC LIMIT ?')
        return [dict(row) for row in self.connection.execute(query, (channel, limit))]

    def receipt(self, identifier):
        return self.connection.execute('SELECT * FROM receipts WHERE id=?', (identifier,)).fetchone()

    def put_receipt(self, identifier, audience, request, live, body, clock):
        self.connection.execute('INSERT INTO receipts VALUES (?,?,?,?,?,?)',
                                (identifier, audience, request, live, canonical(body), clock))
