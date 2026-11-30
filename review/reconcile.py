import json

from requests.intake import read_request
from requests.withdrawal import read_withdrawal


def _read_evidence(connection, number):
    row = connection.execute(
        '''SELECT wr.receipt, rc.emission AS read_emission FROM read_covered_requests rc
           JOIN word_reads wr ON wr.number = rc.read_number
           WHERE rc.request = ?''',
        (number,),
    ).fetchone()
    if row is None:
        return None
    return json.loads(row['receipt']), row['read_emission']


def _carry_pair_cards(connection, card):
    row = connection.execute(
        '''SELECT cp.from_card, cp.to_card FROM carry_policies cp
           JOIN cards c ON c.session = cp.session
           WHERE c.card = ? AND c.card IN (cp.from_card, cp.to_card)''',
        (card,),
    ).fetchone()
    return None if row is None else (row['from_card'], row['to_card'])


def reconcile_request(connection, number):
    request = read_request(connection, number)
    read_evidence = _read_evidence(connection, number)
    if read_evidence is not None:
        receipt, read_emission = read_evidence
        request['status'] = 'fulfilled'
        request['emission'] = read_emission
        request['read'] = receipt
        return request
    pair = _carry_pair_cards(connection, request['card'])
    if pair is not None and request['status'] == 'accepted':
        coverage = connection.execute(
            'SELECT emission FROM covered_requests WHERE request = ?', (number,)
        ).fetchone()
        if coverage is not None:
            request['status'] = 'pending_read'
        return request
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
           LEFT JOIN read_covered_requests q ON q.request = r.number
           LEFT JOIN covered_requests p ON p.request = r.number
           LEFT JOIN withdrawals w ON w.number = o.number
           LEFT JOIN dispatches d ON d.number = o.number
           LEFT JOIN carry_applications ca ON ca.number = o.number
           LEFT JOIN (
               SELECT cp.session, cp.from_card AS card FROM carry_policies cp
               UNION
               SELECT cp.session, cp.to_card AS card FROM carry_policies cp
           ) paired ON paired.session = c.session AND paired.card = c.card
           WHERE c.session = ? AND (
               r.status = 'pending'
               OR (r.status = 'accepted' AND paired.card IS NOT NULL AND q.request IS NULL)
               OR (r.status = 'accepted' AND paired.card IS NULL AND p.request IS NULL)
               OR w.status = 'pending' OR d.status IN ('pending', 'retryable')
               OR ca.status IN ('pending', 'accepted')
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
