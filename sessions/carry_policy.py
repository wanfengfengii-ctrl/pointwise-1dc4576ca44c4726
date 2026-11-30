import json

from sessions.console_store import BusinessError


def read_carry_policy(connection, session):
    row = connection.execute(
        'SELECT * FROM carry_policies WHERE session = ?', (session,)
    ).fetchone()
    return None if row is None else dict(row)


def read_carry_application(connection, number):
    row = connection.execute(
        'SELECT * FROM carry_applications WHERE number = ?', (number,)
    ).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_carry', number)
    result = dict(row)
    if result['transferred'] is not None:
        result['transferred'] = json.loads(result['transferred'])
    return {'kind': 'carry', **result}


def find_card_carry(connection, session, card):
    return connection.execute(
        'SELECT * FROM carry_applications WHERE session = ? AND to_card = ?',
        (session, card),
    ).fetchone()


def source_unread_requests(connection, from_card):
    row = connection.execute(
        'SELECT body FROM confirmed_emissions WHERE card = ?', (from_card,)
    ).fetchone()
    if row is None:
        return []
    body = json.loads(row['body'])
    source_requests = [item['request'] for item in body['coverage']]
    read_requests = {
        item['request']
        for item in connection.execute(
            '''SELECT rc.request FROM read_covered_requests rc
               JOIN word_reads wr ON wr.number = rc.read_number
               WHERE wr.emission = ?''',
            (body['emission'],)
        )
    }
    return [number for number in source_requests if number not in read_requests]


def compute_transferred(connection, from_card):
    return source_unread_requests(connection, from_card)


def set_application(connection, number, status, transferred=None):
    connection.execute(
        'UPDATE carry_applications SET status = ?, transferred = ? WHERE number = ?',
        (status, None if transferred is None else json.dumps(transferred), number),
    )


def store_accept_receipt(connection, number, receipt):
    connection.execute(
        'UPDATE carry_applications SET accept_receipt = ? WHERE number = ?',
        (json.dumps(receipt, ensure_ascii=True), number),
    )


def load_accept_receipt(connection, number):
    row = connection.execute(
        'SELECT accept_receipt FROM carry_applications WHERE number = ?', (number,)
    ).fetchone()
    return None if row is None or row['accept_receipt'] is None else json.loads(row['accept_receipt'])
