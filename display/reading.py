import json

from display.history import load_emission
from sessions.console_store import BusinessError, identifier


class ReadConflict(Exception):
    pass


def _read_word_row(connection, number):
    return connection.execute(
        'SELECT number, emission, word, card, receipt FROM word_reads WHERE number = ?',
        (number,),
    ).fetchone()


def _read_receipt(connection, row):
    return json.loads(row['receipt'])


def find_read_receipt(connection, number):
    row = _read_word_row(connection, number)
    if row is None:
        return None
    return _read_receipt(connection, row)


def find_word_receipt(connection, emission, word):
    row = connection.execute(
        'SELECT receipt FROM word_reads WHERE emission = ? AND word = ?',
        (emission, word),
    ).fetchone()
    return None if row is None else json.loads(row['receipt'])


def list_session_reads(connection, session):
    rows = connection.execute(
        '''SELECT wr.receipt FROM word_reads wr
           JOIN emissions e ON e.sequence = CAST(
               substr(wr.emission, 3) AS INTEGER)
           WHERE e.session = ? ORDER BY wr.rowid''',
        (session,),
    )
    return [json.loads(row['receipt']) for row in rows]


def _bound_read(connection, number):
    row = _read_word_row(connection, number)
    if row is None:
        return None
    return row['emission'], row['word']


def register_carry(store, session, from_card, to_card, policy, cutoff):
    identifier(session, 'session')
    identifier(from_card, 'from')
    identifier(to_card, 'to')
    if policy not in ('on_accept', 'on_target'):
        raise ValueError('invalid carry policy')
    with store.write() as connection:
        row = connection.execute(
            'SELECT from_card, to_card, policy FROM carry_registrations WHERE session = ?',
            (session,),
        ).fetchone()
        if row is not None:
            if dict(row) != {'from_card': from_card, 'to_card': to_card, 'policy': policy}:
                raise ReadConflict('carry pair already binds a different configuration')
        else:
            connection.execute(
                '''INSERT INTO carry_registrations
                   (session, from_card, to_card, policy, cutoff)
                   VALUES (?, ?, ?, ?, 0)''',
                (session, from_card, to_card, policy),
            )
        if cutoff:
            connection.execute(
                'UPDATE carry_registrations SET cutoff = 1 WHERE session = ?', (session,)
            )
        record = connection.execute(
            'SELECT * FROM carry_registrations WHERE session = ?', (session,)
        ).fetchone()
        return dict(record)


def _carry_context(connection, card):
    row = connection.execute(
        'SELECT * FROM carry_registrations WHERE from_card = ? OR to_card = ?',
        (card, card),
    ).fetchone()
    return row


def _emission_coverage(connection, record, word):
    coverage = []
    for item in record.coverage:
        if item['word'] != word:
            continue
        coverage.append({'request': item['request'], 'card': item.get('card', record.card)})
    return coverage


def read_displayed_word(store, number, emission, word):
    identifier(number, 'number')
    identifier(emission, 'emission')
    identifier(word, 'word')
    with store.write() as connection:
        existing = _bound_read(connection, number)
        if existing is not None:
            if existing != (emission, word):
                raise ReadConflict('read number already binds a different emission or word')
            return find_read_receipt(connection, number)
        prefix, _, digits = emission.partition('-')
        if prefix != 'E' or not digits.isdecimal():
            raise BusinessError(400, 'invalid_identifier', 'invalid emission')
        sequence_row = connection.execute(
            'SELECT sequence FROM emissions WHERE sequence = ?', (int(digits),)
        ).fetchone()
        if sequence_row is None:
            raise BusinessError(404, 'unknown_emission', emission)
        record = load_emission(connection, sequence_row['sequence'])
        if not any(item['word'] == word for item in record.words):
            raise BusinessError(404, 'unknown_word', word)
        first = find_word_receipt(connection, emission, word)
        if first is not None:
            raise ReadConflict('word already has a first reading receipt')
        carry = _carry_context(connection, record.card)
        if carry is not None and record.card == carry['from_card'] and carry['cutoff']:
            raise ReadConflict('carry cutoff passed for source card word')
        coverage = _emission_coverage(connection, record, word)
        receipt = {
            'number': number,
            'card': record.card,
            'emission': emission,
            'word': word,
            'coverage': coverage,
        }
        connection.execute(
            '''INSERT INTO word_reads (number, emission, word, card, receipt)
               VALUES (?, ?, ?, ?, ?)''',
            (number, emission, word, record.card, json.dumps(receipt, ensure_ascii=True)),
        )
        connection.executemany(
            '''INSERT INTO read_coverage (read_number, request, original_card)
               VALUES (?, ?, ?)''',
            [(number, item['request'], item['card']) for item in coverage],
        )
        return receipt
