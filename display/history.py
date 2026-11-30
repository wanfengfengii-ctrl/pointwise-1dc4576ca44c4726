import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class EmissionRecord:
    sequence: int
    card: str
    session: str
    version: str
    dispatch: str
    attempt: int
    words: list
    coverage: list

    def as_dict(self):
        return {'emission': f'E-{self.sequence}', **asdict(self)}


def _record(row):
    if row is None:
        return None
    values = dict(row)
    values['words'] = json.loads(values['words'])
    values['coverage'] = json.loads(values['coverage'])
    return EmissionRecord(**values)


def store_emission(connection, envelope, composed):
    cursor = connection.execute(
        '''INSERT INTO emissions (card, session, version, dispatch, attempt, words, coverage)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (
            envelope['card'], envelope['session'], envelope['version'], envelope['dispatch'],
            envelope['attempt'], json.dumps(composed.words, ensure_ascii=False),
            json.dumps(composed.coverage, ensure_ascii=False),
        ),
    )
    return load_emission(connection, cursor.lastrowid)


def load_emission(connection, sequence):
    row = connection.execute('SELECT * FROM emissions WHERE sequence = ?', (sequence,)).fetchone()
    return _record(row)


def load_card_emission(connection, card):
    row = connection.execute('SELECT * FROM emissions WHERE card = ?', (card,)).fetchone()
    return _record(row)


def list_session_emissions(connection, session):
    rows = connection.execute(
        'SELECT * FROM emissions WHERE session = ? ORDER BY sequence', (session,)
    )
    return [_record(row) for row in rows]
