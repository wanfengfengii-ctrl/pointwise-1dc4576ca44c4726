from requests.dispatch import read_dispatch, recover_dispatch
from requests.intake import read_operation_number
from requests.withdrawal import read_withdrawal
from review.reconcile import reconcile_request
from sessions.console_store import BusinessError, identifier


def lookup_operation(store, screen, number):
    identifier(number, 'number')
    with store.read() as connection:
        operation = read_operation_number(connection, number)
        if operation is None:
            raise BusinessError(404, 'unknown_number', number)
        if operation['kind'] == 'request':
            return reconcile_request(connection, number)
        if operation['kind'] == 'withdraw':
            return read_withdrawal(connection, number)
        result = read_dispatch(connection, number)
    if result['status'] == 'pending':
        return recover_dispatch(store, screen, number)
    return result
