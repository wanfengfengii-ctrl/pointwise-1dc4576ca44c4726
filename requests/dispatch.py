import json

from requests.intake import (
    bind_operation_number, check_operation_number, read_operation_number, settle_deferred_request,
)
from requests.membership import read_card_gate, select_effective_members
from requests.withdrawal import settle_deferred_withdrawal
from sessions.cards import load_card_context
from sessions.console_store import BusinessError, identifier


def _dispatch_row(connection, number):
    return connection.execute(
        'SELECT number, card, status, attempt, result FROM dispatches WHERE number = ?', (number,)
    ).fetchone()


def read_dispatch(connection, number):
    row = _dispatch_row(connection, number)
    if row is None:
        raise BusinessError(404, 'unknown_dispatch', number)
    result = {'kind': 'emit', 'number': number, 'card': row['card'], 'status': row['status']}
    if row['status'] == 'lit':
        result['emission'] = json.loads(row['result'])
    return result


def _set_dispatch(connection, number, status, attempt=None, result=None):
    connection.execute(
        'UPDATE dispatches SET status = ?, attempt = ?, result = ? WHERE number = ?',
        (status, attempt, result, number),
    )


def _start_attempt(connection, number, card):
    existing = read_operation_number(connection, number)
    if existing is not None:
        check_operation_number(existing, 'emit', card, card)
        if _dispatch_row(connection, number)['status'] != 'retryable':
            return None
    context = load_card_context(connection, card)
    gate = read_card_gate(connection, card)
    if gate == 'pending':
        raise BusinessError(409, 'card_busy', card)
    if gate != 'lit' and context.session_status != 'open':
        raise BusinessError(409, 'session_closed', context.session)
    if bind_operation_number(connection, number, 'emit', card, card):
        connection.execute(
            "INSERT INTO dispatches (number, card, status) VALUES (?, ?, 'retryable')", (number, card)
        )
    if gate == 'lit':
        row = connection.execute(
            'SELECT body FROM confirmed_emissions WHERE card = ?', (card,)
        ).fetchone()
        _set_dispatch(connection, number, 'lit', result=row['body'])
        return None
    selection = select_effective_members(connection, card)
    if not selection.members:
        _set_dispatch(connection, number, 'empty')
        return None
    cursor = connection.execute(
        "INSERT INTO console_attempts (number, envelope) VALUES (?, '')", (number,)
    )
    attempt = cursor.lastrowid
    envelope = {
        'attempt': attempt, 'dispatch': number, 'card': card, 'session': context.session,
        'version': context.version, 'members': selection.members,
    }
    connection.execute(
        'UPDATE console_attempts SET envelope = ? WHERE attempt = ?', (json.dumps(envelope), attempt)
    )
    _set_dispatch(connection, number, 'pending', attempt=attempt)
    return envelope


def _pending_envelope(connection, attempt):
    row = connection.execute(
        'SELECT envelope FROM console_attempts WHERE attempt = ?', (attempt,)
    ).fetchone()
    return json.loads(row['envelope'])


def _settle_edits(connection, card, displayed):
    operations = connection.execute(
        '''SELECT o.kind, o.number FROM operations o
           LEFT JOIN requests r ON r.number = o.number
           LEFT JOIN withdrawals w ON w.number = o.number
           WHERE o.card = ? AND (r.status = 'pending' OR w.status = 'pending')
           ORDER BY o.seq''',
        (card,),
    ).fetchall()
    for operation in operations:
        if operation['kind'] == 'request':
            settle_deferred_request(connection, operation['number'], displayed)
        else:
            settle_deferred_withdrawal(connection, operation['number'], displayed)


def _matching_emission(envelope, emission):
    if not isinstance(emission, dict):
        return False
    identity = ('attempt', 'dispatch', 'card', 'session', 'version')
    if any(emission.get(key) != envelope[key] for key in identity):
        return False
    sequence = emission.get('sequence')
    if type(sequence) is not int or not 1 <= sequence <= 2**63 - 1:
        return False
    if emission.get('emission') != f'E-{sequence}' or not isinstance(emission.get('words'), list):
        return False
    members = envelope['members']
    expected = [{'request': row['request'], 'word': row['word']} for row in members]
    return emission.get('coverage') == expected


def _confirm_emission(connection, emission):
    body = json.dumps(emission, ensure_ascii=True)
    connection.execute(
        '''INSERT INTO confirmed_emissions (emission, card, session, sequence, body)
           VALUES (?, ?, ?, ?, ?)''',
        (emission['emission'], emission['card'], emission['session'], emission['sequence'], body),
    )
    connection.executemany(
        'INSERT INTO covered_requests (request, emission) VALUES (?, ?)',
        [(item['request'], emission['emission']) for item in emission['coverage']],
    )
    _set_dispatch(connection, emission['dispatch'], 'lit', result=body)
    _settle_edits(connection, emission['card'], displayed=True)


def apply_screen_outcome(store, envelope, outcome):
    number = envelope['dispatch']
    with store.write() as connection:
        row = _dispatch_row(connection, number)
        current = row['status'] == 'pending' and row['attempt'] == envelope['attempt']
        if not current or outcome is None or outcome.get('attempt') != envelope['attempt']:
            return read_dispatch(connection, number)
        if outcome.get('status') == 'not_lit':
            _set_dispatch(connection, number, 'retryable')
            _settle_edits(connection, envelope['card'], displayed=False)
        elif outcome.get('status') == 'lit' and _matching_emission(envelope, outcome.get('emission')):
            _confirm_emission(connection, outcome['emission'])
        return read_dispatch(connection, number)


def recover_dispatch(store, screen, number):
    with store.read() as connection:
        current = read_dispatch(connection, number)
        if current['status'] != 'pending':
            return current
        attempt = _dispatch_row(connection, number)['attempt']
        envelope = _pending_envelope(connection, attempt)
    outcome = screen.settle_attempt(envelope)
    return apply_screen_outcome(store, envelope, outcome)


def dispatch_card(store, screen, number, card):
    identifier(number, 'number')
    identifier(card, 'card')
    with store.read() as connection:
        previous = read_operation_number(connection, number)
        if previous is not None:
            check_operation_number(previous, 'emit', card, card)
        needs_recovery = previous is not None and read_dispatch(connection, number)['status'] == 'pending'
    if needs_recovery:
        outcome = recover_dispatch(store, screen, number)
        if outcome['status'] != 'retryable':
            return outcome
    with store.write() as connection:
        envelope = _start_attempt(connection, number, card)
        if envelope is None:
            return read_dispatch(connection, number)
    return apply_screen_outcome(store, envelope, screen.deliver(envelope))
