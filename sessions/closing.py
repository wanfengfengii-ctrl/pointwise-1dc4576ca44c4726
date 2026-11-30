from review.receipts import find_close_receipt, store_report_receipt
from review.reconcile import read_unsettled_work
from review.report import build_closed_report
from sessions.console_store import BusinessError, identifier
from sessions.read_sync import sync_session_reads


def close_reading(store, screen, session, number):
    identifier(session, 'session')
    identifier(number, 'number')
    with store.write() as connection:
        prior = find_close_receipt(connection, number)
        if prior is not None:
            if prior['session'] != session:
                raise BusinessError(409, 'number_conflict', 'close number already binds a different session')
            return prior
        reading = connection.execute(
            'SELECT version, status FROM readings WHERE session = ?', (session,)
        ).fetchone()
        if reading is None:
            raise BusinessError(404, 'unknown_session', session)
        if reading['status'] == 'closed':
            raise BusinessError(409, 'session_closed', session)
        sync_session_reads(connection, screen, session)
        unsettled = read_unsettled_work(connection, session)
        if unsettled:
            raise BusinessError(409, 'unsettled_work', ', '.join(unsettled))
        report = build_closed_report(connection, session, reading['version'], f'R-{number}')
        receipt = store_report_receipt(connection, number, report)
        connection.execute("UPDATE readings SET status = 'closed' WHERE session = ?", (session,))
        return receipt
