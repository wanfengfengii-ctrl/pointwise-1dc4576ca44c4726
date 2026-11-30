from requests.intake import (
    bind_operation_number, check_operation_number, read_operation_number, read_request,
)
from requests.membership import read_card_gate
from sessions.cards import load_card_context
from sessions.console_store import BusinessError, identifier


def read_withdrawal(connection, number):
    row = connection.execute(
        'SELECT number, request, status, reason FROM withdrawals WHERE number = ?', (number,)
    ).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_withdrawal', number)
    result = dict(row)
    if result['reason'] is None:
        del result['reason']
    return {'kind': 'withdraw', **result}


def _withdrawal_error(target, gate):
    if target['status'] == 'withdrawn':
        return 'already_withdrawn'
    if gate == 'lit':
        return 'already_displayed' if target['status'] == 'accepted' else 'card_already_lit'
    if target['status'] == 'accepted' or (gate == 'pending' and target['status'] == 'pending'):
        return None
    return 'request_not_effective'


def _mark_withdrawn(connection, request):
    connection.execute("UPDATE requests SET status = 'withdrawn' WHERE number = ?", (request,))


def withdraw_request(store, number, request):
    identifier(number, 'number')
    identifier(request, 'request')
    with store.write() as connection:
        existing = read_operation_number(connection, number)
        if existing is not None:
            check_operation_number(existing, 'withdraw', existing['card'], request)
            return read_withdrawal(connection, number)
        target = read_request(connection, request)
        context = load_card_context(connection, target['card'])
        gate = read_card_gate(connection, context.card)
        reason = _withdrawal_error(target, gate)
        if reason:
            raise BusinessError(409, reason, request)
        if context.session_status != 'open':
            raise BusinessError(409, 'session_closed', context.session)
        bind_operation_number(connection, number, 'withdraw', context.card, request)
        status = 'pending' if gate == 'pending' else 'withdrawn'
        connection.execute(
            'INSERT INTO withdrawals (number, request, status) VALUES (?, ?, ?)',
            (number, request, status),
        )
        if status == 'withdrawn':
            _mark_withdrawn(connection, request)
        return read_withdrawal(connection, number)


def settle_deferred_withdrawal(connection, number, displayed):
    withdrawal = read_withdrawal(connection, number)
    if withdrawal['status'] != 'pending':
        return
    target = read_request(connection, withdrawal['request'])
    reason = _withdrawal_error(target, 'lit' if displayed else 'editable')
    status = 'rejected' if reason else 'withdrawn'
    connection.execute(
        'UPDATE withdrawals SET status = ?, reason = ? WHERE number = ?',
        (status, reason, number),
    )
    if reason is None:
        _mark_withdrawn(connection, withdrawal['request'])
