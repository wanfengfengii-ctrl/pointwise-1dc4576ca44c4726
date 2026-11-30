import json

from sessions.console_store import BusinessError, identifier


def store_report_receipt(connection, number, report):
    connection.execute(
        'INSERT INTO close_receipts (number, session, report, body) VALUES (?, ?, ?, ?)',
        (number, report['session'], report['report'], json.dumps(report, ensure_ascii=True)),
    )
    return find_close_receipt(connection, number)


def find_close_receipt(connection, number):
    row = connection.execute(
        'SELECT number, session, report FROM close_receipts WHERE number = ?', (number,)
    ).fetchone()
    return {'status': 'closed', **dict(row)} if row is not None else None


def load_frozen_report(store, report):
    identifier(report, 'report')
    with store.read() as connection:
        row = connection.execute(
            'SELECT body FROM close_receipts WHERE report = ?', (report,)
        ).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_report', report)
    return json.loads(row['body'])
