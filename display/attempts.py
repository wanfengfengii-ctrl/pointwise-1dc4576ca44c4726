import hashlib
import json

from display.history import load_emission


class AttemptConflict(Exception):
    pass


def delivery_signature(envelope):
    identity = {'dispatch', 'card', 'session', 'version'}
    if not isinstance(envelope, dict) or envelope.keys() != identity | {'attempt', 'members'}:
        raise ValueError('invalid delivery fields')
    if any(not isinstance(envelope[key], str) or not envelope[key] for key in identity):
        raise ValueError('invalid delivery identity')
    attempt = envelope['attempt']
    if type(attempt) is not int or not 1 <= attempt <= 2**63 - 1:
        raise ValueError('invalid attempt')
    members = envelope['members']
    if not isinstance(members, list) or not members:
        raise ValueError('invalid or empty delivery members')
    requests = set()
    words = {}
    positions = {}
    for member in members:
        if not isinstance(member, dict) or not (
            member.keys() == {'request', 'word', 'text', 'position'}
            or member.keys() == {'request', 'word', 'text', 'position', 'card'}
        ):
            raise ValueError('invalid member fields')
        if any(not isinstance(member[key], str) or not member[key].strip()
               for key in ('request', 'word', 'text')):
            raise ValueError('invalid member identity or text')
        request, word, text, position = (
            member['request'], member['word'], member['text'], member['position']
        )
        if type(position) is not int or not 1 <= position <= 2**63 - 1:
            raise ValueError('invalid word position')
        if request in requests:
            raise ValueError('duplicate member')
        if words.setdefault(word, (text, position)) != (text, position):
            raise ValueError('inconsistent word definition')
        if positions.setdefault(position, word) != word:
            raise ValueError('duplicate word position')
        requests.add(request)
    encoded = json.dumps(envelope, sort_keys=True, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(encoded).hexdigest()


def find_attempt(connection, envelope, signature):
    row = connection.execute(
        'SELECT * FROM attempts WHERE attempt = ?', (envelope['attempt'],)
    ).fetchone()
    if row is not None and row['signature'] != signature:
        raise AttemptConflict('attempt already binds a different delivery')
    return row


def attempt_outcome(connection, row):
    outcome = {'status': row['status'], 'attempt': row['attempt']}
    if row['status'] == 'lit':
        outcome['emission'] = load_emission(connection, row['sequence']).as_dict()
    return outcome


def _record_attempt(connection, envelope, signature, status, sequence):
    connection.execute(
        '''INSERT INTO attempts (attempt, dispatch, card, signature, status, sequence)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (envelope['attempt'], envelope['dispatch'], envelope['card'], signature, status, sequence),
    )
    return find_attempt(connection, envelope, signature)


def record_lit_attempt(connection, envelope, signature, emission):
    return _record_attempt(connection, envelope, signature, 'lit', emission.sequence)


def settle_attempt(store, envelope):
    signature = delivery_signature(envelope)
    with store.write() as connection:
        row = find_attempt(connection, envelope, signature)
        if row is None:
            row = _record_attempt(connection, envelope, signature, 'not_lit', None)
        return attempt_outcome(connection, row)
