from requests.dispatch import read_dispatch, recover_dispatch
from requests.intake import read_operation_number
from requests.withdrawal import read_withdrawal
from review.reconcile import reconcile_request
from sessions.carry_policy import (
    load_accept_receipt, read_carry_application, read_carry_policy,
)
from sessions.carry import carry_receipt
from sessions.console_store import BusinessError, identifier
from sessions.read_sync import sync_session_reads


def lookup_operation(store, screen, number):
    identifier(number, 'number')
    with store.write() as connection:
        operation = read_operation_number(connection, number)
        if operation is None:
            raise BusinessError(404, 'unknown_number', number)
        if operation['kind'] == 'request':
            sync_session_reads(connection, screen, _session_of(connection, operation['card']))
            return reconcile_request(connection, number)
        if operation['kind'] == 'withdraw':
            return read_withdrawal(connection, number)
        if operation['kind'] == 'carry':
            application = read_carry_application(connection, number)
            snapshot = load_accept_receipt(connection, number)
            if snapshot is not None:
                return snapshot
            policy = read_carry_policy(connection, application['session'])['policy']
            return carry_receipt(application, policy)
        result = read_dispatch(connection, number)
    if result['status'] == 'pending':
        return recover_dispatch(store, screen, number)
    return result


def _session_of(connection, card):
    return connection.execute(
        'SELECT session FROM cards WHERE card = ?', (card,)
    ).fetchone()['session']
