import json

from requests.intake import (
    bind_operation_number, check_operation_number, read_operation_number, settle_deferred_request,
)
from requests.membership import read_card_gate, select_effective_members
from requests.withdrawal import settle_deferred_withdrawal
from sessions.carry_policy import (
    compute_transferred, find_card_carry, read_carry_policy, set_application,
)
from sessions.read_sync import sync_session_reads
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


def _envelope_coverage(members, envelope_card=None):
    carry_delivery = envelope_card is not None and any('card' in row for row in members)
    coverage = []
    for row in members:
        entry = {'request': row['request'], 'word': row['word']}
        if 'card' in row:
            entry['card'] = row['card']
        elif carry_delivery:
            entry['card'] = envelope_card
        coverage.append(entry)
    return coverage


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
    if gate != 'lit':
        _require_carry_ready(connection, card, context)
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
    return emission.get('coverage') == _envelope_coverage(
        envelope['members'], envelope['card'])


def _confirm_emission(connection, emission):
    body = json.dumps(emission, ensure_ascii=True)
    connection.execute(
        '''INSERT INTO confirmed_emissions (emission, card, session, sequence, body)
           VALUES (?, ?, ?, ?, ?)''',
        (emission['emission'], emission['card'], emission['session'], emission['sequence'], body),
    )
    connection.executemany(
        'INSERT OR IGNORE INTO covered_requests (request, emission) VALUES (?, ?)',
        [(item['request'], emission['emission']) for item in emission['coverage']],
    )
    _set_dispatch(connection, emission['dispatch'], 'lit', result=body)
    _settle_edits(connection, emission['card'], displayed=True)


def _require_carry_ready(connection, card, context):
    policy = read_carry_policy(connection, context.session)
    if policy is None or policy['to_card'] != card:
        return
    application = find_card_carry(connection, context.session, card)
    if application is None or application['status'] == 'pending':
        raise BusinessError(409, 'carry_not_accepted', card)


def _finalize_carry(store, screen, card):
    with store.write() as connection:
        context = load_card_context(connection, card)
        policy = read_carry_policy(connection, context.session)
        if policy is None or policy['to_card'] != card:
            return
        application = find_card_carry(connection, context.session, card)
        if application is None or application['status'] == 'completed':
            return
        sync_session_reads(connection, screen, context.session)
        transferred = compute_transferred(connection, policy['from_card'])
        set_application(connection, application['number'], 'completed', transferred)
        registration = {
            'session': context.session,
            'from': policy['from_card'],
            'to': policy['to_card'],
            'policy': policy['policy'],
            'cutoff': True,
        }
    screen.register_carry(registration)


def apply_screen_outcome(store, screen, envelope, outcome):
    number = envelope['dispatch']
    with store.write() as connection:
        row = _dispatch_row(connection, number)
        current = row['status'] == 'pending' and row['attempt'] == envelope['attempt']
        if not current or outcome is None or outcome.get('attempt') != envelope['attempt']:
            return read_dispatch(connection, number)
        lit = False
        if outcome.get('status') == 'not_lit':
            _set_dispatch(connection, number, 'retryable')
            _settle_edits(connection, envelope['card'], displayed=False)
        elif outcome.get('status') == 'lit' and _matching_emission(envelope, outcome.get('emission')):
            _confirm_emission(connection, outcome['emission'])
            lit = True
        terminal = read_dispatch(connection, number)
    if lit:
        _finalize_carry(store, screen, envelope['card'])
    return terminal


def recover_dispatch(store, screen, number):
    with store.read() as connection:
        current = read_dispatch(connection, number)
        if current['status'] != 'pending':
            return current
        attempt = _dispatch_row(connection, number)['attempt']
        envelope = _pending_envelope(connection, attempt)
    outcome = screen.settle_attempt(envelope)
    return apply_screen_outcome(store, screen, envelope, outcome)


def _finish_empty(store, screen, number, card):
    with store.write() as connection:
        row = _dispatch_row(connection, number)
        if row['status'] != 'empty':
            return None
        context = load_card_context(connection, card)
        sync_session_reads(connection, screen, context.session)
    _finalize_carry(store, screen, card)
    with store.read() as connection:
        return read_dispatch(connection, number)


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
            if outcome['status'] == 'empty':
                finalized = _finish_empty(store, screen, number, card)
                if finalized is not None:
                    return finalized
            return outcome
    with store.write() as connection:
        envelope = _start_attempt(connection, number, card)
        if envelope is None:
            terminal = read_dispatch(connection, number)
            was_empty = terminal['status'] == 'empty'
        else:
            terminal, was_empty = None, False
    if envelope is None:
        if was_empty:
            finalized = _finish_empty(store, screen, number, card)
            if finalized is not None:
                return finalized
        return terminal
    return apply_screen_outcome(store, screen, envelope, screen.deliver(envelope))
