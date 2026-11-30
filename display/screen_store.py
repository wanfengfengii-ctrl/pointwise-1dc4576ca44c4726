import sqlite3
from contextlib import closing, contextmanager


SCHEMA = '''
CREATE TABLE IF NOT EXISTS emissions (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    card TEXT NOT NULL UNIQUE,
    session TEXT NOT NULL,
    version TEXT NOT NULL,
    dispatch TEXT NOT NULL UNIQUE,
    attempt INTEGER NOT NULL UNIQUE,
    words TEXT NOT NULL,
    coverage TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS screen_session_sequence ON emissions(session, sequence);
CREATE TABLE IF NOT EXISTS attempts (
    attempt INTEGER PRIMARY KEY CHECK (attempt > 0),
    dispatch TEXT NOT NULL,
    card TEXT NOT NULL,
    signature TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('lit', 'not_lit')),
    sequence INTEGER REFERENCES emissions(sequence),
    CHECK ((status = 'lit') = (sequence IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS carry_registrations (
    session TEXT PRIMARY KEY,
    from_card TEXT NOT NULL,
    to_card TEXT NOT NULL,
    policy TEXT NOT NULL CHECK (policy IN ('on_accept', 'on_target')),
    cutoff INTEGER NOT NULL CHECK (cutoff IN (0, 1))
);
CREATE TABLE IF NOT EXISTS word_reads (
    number TEXT PRIMARY KEY,
    emission TEXT NOT NULL,
    word TEXT NOT NULL,
    card TEXT NOT NULL,
    receipt TEXT NOT NULL,
    UNIQUE (emission, word)
);
CREATE TABLE IF NOT EXISTS read_coverage (
    read_number TEXT NOT NULL REFERENCES word_reads(number),
    request TEXT NOT NULL,
    original_card TEXT NOT NULL,
    PRIMARY KEY (read_number, request)
);
'''


class ScreenStore:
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
