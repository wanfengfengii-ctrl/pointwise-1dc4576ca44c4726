import re
import sqlite3
from contextlib import closing, contextmanager


class BusinessError(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code


def identifier(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', value):
        raise BusinessError(400, 'invalid_identifier', f'invalid {field}')
    return value


SCHEMA = '''
CREATE TABLE IF NOT EXISTS wordbooks (
    version TEXT PRIMARY KEY,
    proof TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS words (
    version TEXT NOT NULL REFERENCES wordbooks(version),
    word TEXT NOT NULL,
    text TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position > 0),
    PRIMARY KEY (version, word),
    UNIQUE (version, position)
);
CREATE TABLE IF NOT EXISTS readings (
    session TEXT PRIMARY KEY,
    version TEXT NOT NULL REFERENCES wordbooks(version),
    status TEXT NOT NULL CHECK (status IN ('open', 'closed'))
);
CREATE TABLE IF NOT EXISTS segments (
    session TEXT NOT NULL REFERENCES readings(session),
    segment TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position > 0),
    PRIMARY KEY (session, segment),
    UNIQUE (session, position)
);
CREATE TABLE IF NOT EXISTS cards (
    card TEXT PRIMARY KEY,
    session TEXT NOT NULL,
    segment TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position > 0),
    FOREIGN KEY (session, segment) REFERENCES segments(session, segment),
    UNIQUE (session, segment, position)
);
CREATE TABLE IF NOT EXISTS operations (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('request', 'withdraw', 'emit', 'carry')),
    card TEXT NOT NULL REFERENCES cards(card),
    argument TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS operations_by_card ON operations(card, seq);
CREATE TABLE IF NOT EXISTS carry_policies (
    session TEXT PRIMARY KEY REFERENCES readings(session),
    from_card TEXT NOT NULL REFERENCES cards(card),
    to_card TEXT NOT NULL REFERENCES cards(card),
    policy TEXT NOT NULL CHECK (policy IN ('on_accept', 'on_target'))
);
CREATE TABLE IF NOT EXISTS carry_applications (
    number TEXT PRIMARY KEY REFERENCES operations(number),
    session TEXT NOT NULL REFERENCES readings(session),
    from_card TEXT NOT NULL REFERENCES cards(card),
    to_card TEXT NOT NULL REFERENCES cards(card),
    status TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'completed')),
    transferred TEXT,
    accept_receipt TEXT
);
CREATE TABLE IF NOT EXISTS requests (
    number TEXT PRIMARY KEY REFERENCES operations(number),
    card TEXT NOT NULL REFERENCES cards(card),
    word TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'pending', 'withdrawn', 'rejected')),
    reason TEXT
);
CREATE INDEX IF NOT EXISTS requests_by_card ON requests(card, status);
CREATE TABLE IF NOT EXISTS withdrawals (
    number TEXT PRIMARY KEY REFERENCES operations(number),
    request TEXT NOT NULL REFERENCES requests(number),
    status TEXT NOT NULL CHECK (status IN ('withdrawn', 'pending', 'rejected')),
    reason TEXT
);
CREATE TABLE IF NOT EXISTS dispatches (
    number TEXT PRIMARY KEY REFERENCES operations(number),
    card TEXT NOT NULL REFERENCES cards(card),
    status TEXT NOT NULL CHECK (status IN ('pending', 'retryable', 'empty', 'lit')),
    attempt INTEGER REFERENCES console_attempts(attempt),
    result TEXT,
    CHECK ((status = 'pending') = (attempt IS NOT NULL)),
    CHECK ((status = 'lit') = (result IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_dispatch
    ON dispatches(card) WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS console_attempts (
    attempt INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL REFERENCES dispatches(number),
    envelope TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS confirmed_emissions (
    emission TEXT PRIMARY KEY,
    card TEXT NOT NULL UNIQUE REFERENCES cards(card),
    session TEXT NOT NULL REFERENCES readings(session),
    sequence INTEGER NOT NULL UNIQUE CHECK (sequence > 0),
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS confirmed_by_session ON confirmed_emissions(session, sequence);
CREATE TABLE IF NOT EXISTS covered_requests (
    request TEXT PRIMARY KEY REFERENCES requests(number),
    emission TEXT NOT NULL REFERENCES confirmed_emissions(emission)
);
CREATE TABLE IF NOT EXISTS close_receipts (
    number TEXT PRIMARY KEY,
    session TEXT NOT NULL UNIQUE REFERENCES readings(session),
    report TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS word_reads (
    number TEXT PRIMARY KEY,
    session TEXT NOT NULL REFERENCES readings(session),
    emission TEXT NOT NULL,
    word TEXT NOT NULL,
    card TEXT NOT NULL,
    receipt TEXT NOT NULL,
    UNIQUE (emission, word)
);
CREATE TABLE IF NOT EXISTS read_covered_requests (
    request TEXT PRIMARY KEY REFERENCES requests(number),
    read_number TEXT NOT NULL REFERENCES word_reads(number),
    emission TEXT NOT NULL,
    original_card TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS read_covered_by_emission ON read_covered_requests(emission);
'''

MIGRATION = '''
PRAGMA foreign_keys = OFF;
CREATE TABLE operations_new (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('request', 'withdraw', 'emit', 'carry')),
    card TEXT NOT NULL,
    argument TEXT NOT NULL
);
INSERT INTO operations_new (seq, number, kind, card, argument)
    SELECT seq, number, kind, card, argument FROM operations;
DROP TABLE operations;
ALTER TABLE operations_new RENAME TO operations;
CREATE INDEX IF NOT EXISTS operations_by_card ON operations(card, seq);
PRAGMA foreign_keys = ON;
'''


class ConsoleStore:
    def __init__(self, path):
        self.path = path

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return connection

    def initialize(self):
        with closing(self._connect()) as connection:
            connection.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')
            kind_rule = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'operations'"
            ).fetchone()
            if kind_rule is not None and "'carry'" not in kind_rule['sql']:
                connection.executescript('BEGIN IMMEDIATE;\n' + MIGRATION + '\nCOMMIT;')

    @contextmanager
    def read(self):
        with closing(self._connect()) as connection:
            connection.execute('BEGIN')
            yield connection

    @contextmanager
    def write(self):
        with closing(self._connect()) as connection:
            connection.execute('BEGIN IMMEDIATE')
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
