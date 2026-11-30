import json


def _stored_reads(connection, session):
    rows = connection.execute(
        'SELECT number FROM word_reads WHERE session = ?', (session,)
    )
    return {row['number'] for row in rows}


def sync_session_reads(connection, screen, session):
    history = screen.read_history(session)
    if history is None:
        return []
    known = _stored_reads(connection, session)
    for receipt in history['reads']:
        if receipt['number'] in known:
            continue
        connection.execute(
            '''INSERT INTO word_reads (number, session, emission, word, card, receipt)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (
                receipt['number'], session, receipt['emission'], receipt['word'],
                receipt['card'], json.dumps(receipt, ensure_ascii=True),
            ),
        )
        for item in receipt['coverage']:
            connection.execute(
                '''INSERT OR REPLACE INTO read_covered_requests
                   (request, read_number, emission, original_card)
                   VALUES (?, ?, ?, ?)''',
                (item['request'], receipt['number'], receipt['emission'], item['card']),
            )
        known.add(receipt['number'])
    return history['reads']
