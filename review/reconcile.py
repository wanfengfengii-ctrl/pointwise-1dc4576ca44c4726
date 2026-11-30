import json

from requests.intake import read_request
from requests.withdrawal import read_withdrawal


def reconcile_request(connection, number):
    request = read_request(connection, number)
    coverage = connection.execute(
        'SELECT emission FROM covered_requests WHERE request = ?', (number,)
    ).fetchone()
    if request['status'] == 'accepted' and coverage is not None:
        request['status'] = 'fulfilled'
        request['emission'] = coverage['emission']
    return request


def read_unsettled_work(connection, session):
    rows = connection.execute(
        '''SELECT o.number FROM operations o
           JOIN cards c ON c.card = o.card
           LEFT JOIN requests r ON r.number = o.number
           LEFT JOIN covered_requests p ON p.request = r.number
           LEFT JOIN withdrawals w ON w.number = o.number
           LEFT JOIN dispatches d ON d.number = o.number
           WHERE c.session = ? AND (
               r.status = 'pending' OR (r.status = 'accepted' AND p.request IS NULL)
               OR w.status = 'pending' OR d.status IN ('pending', 'retryable')
           ) ORDER BY o.seq''',
        (session,),
    )
    return [row['number'] for row in rows]


def collect_session_facts(connection, session):
    operations = connection.execute(
        '''SELECT o.number, o.kind FROM operations o JOIN cards c ON c.card = o.card
           WHERE c.session = ? AND o.kind IN ('request', 'withdraw') ORDER BY o.seq''',
        (session,),
    )
    requests, withdrawals = [], []
    for row in operations:
        if row['kind'] == 'request':
            requests.append(reconcile_request(connection, row['number']))
        else:
            withdrawals.append(read_withdrawal(connection, row['number']))
    emissions = connection.execute(
        'SELECT body FROM confirmed_emissions WHERE session = ?', (session,)
    )
    return {
        'requests': requests,
        'withdrawals': withdrawals,
        'emissions': [json.loads(row['body']) for row in emissions],
    }
