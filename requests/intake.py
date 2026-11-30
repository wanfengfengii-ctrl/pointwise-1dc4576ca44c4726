from catalog.versions import find_version_word
from requests.membership import read_card_gate
from sessions.cards import load_card_context
from sessions.console_store import BusinessError, identifier


def read_operation_number(connection, number):
    return connection.execute(
        'SELECT kind, card, argument FROM operations WHERE number = ?', (number,)
    ).fetchone()


def check_operation_number(operation, kind, card, argument):
    if (operation['kind'], operation['card'], operation['argument']) != (kind, card, argument):
        raise BusinessError(409, 'number_conflict', 'number already binds a different action')


def bind_operation_number(connection, number, kind, card, argument):
    existing = read_operation_number(connection, number)
    if existing is not None:
        check_operation_number(existing, kind, card, argument)
        return False
    connection.execute(
        'INSERT INTO operations (number, kind, card, argument) VALUES (?, ?, ?, ?)',
        (number, kind, card, argument),
    )
    return True


def read_request(connection, number):
    row = connection.execute(
        'SELECT number, card, word, status, reason FROM requests WHERE number = ?', (number,)
    ).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_request', number)
    result = dict(row)
    if result['reason'] is None:
        del result['reason']
    return {'kind': 'request', **result}


def submit_request(store, number, card, word):
    identifier(number, 'number')
    identifier(card, 'card')
    identifier(word, 'word')
    with store.write() as connection:
        existing = read_operation_number(connection, number)
        if existing is not None:
            check_operation_number(existing, 'request', card, word)
            return read_request(connection, number)
        context = load_card_context(connection, card)
        find_version_word(connection, context.version, word)
        gate = read_card_gate(connection, card)
        if gate == 'lit':
            raise BusinessError(409, 'card_already_lit', card)
        if context.session_status != 'open':
            raise BusinessError(409, 'session_closed', context.session)
        bind_operation_number(connection, number, 'request', card, word)
        status = 'pending' if gate == 'pending' else 'accepted'
        connection.execute(
            'INSERT INTO requests (number, card, word, status) VALUES (?, ?, ?, ?)',
            (number, card, word, status),
        )
        return read_request(connection, number)


def settle_deferred_request(connection, number, displayed):
    status, reason = ('rejected', 'card_already_lit') if displayed else ('accepted', None)
    connection.execute(
        "UPDATE requests SET status = ?, reason = ? WHERE number = ? AND status = 'pending'",
        (status, reason, number),
    )
