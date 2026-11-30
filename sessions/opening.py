from catalog.versions import load_wordbook
from sessions.cards import register_cards
from sessions.console_store import BusinessError, identifier
from sessions.segments import register_segments, validate_segments


def open_reading(store, session, version, segments):
    identifier(session, 'session')
    identifier(version, 'version')
    agenda = validate_segments(segments)
    with store.write() as connection:
        load_wordbook(connection, version)
        if connection.execute('SELECT 1 FROM readings WHERE session = ?', (session,)).fetchone():
            raise BusinessError(409, 'session_conflict', session)
        connection.execute(
            "INSERT INTO readings (session, version, status) VALUES (?, ?, 'open')",
            (session, version),
        )
        register_segments(connection, session, agenda)
        register_cards(connection, session, agenda)
    return {
        'status': 'open',
        'session': session,
        'version': version,
        'segments': [
            {'segment': name, 'position': position, 'cards': list(cards)}
            for name, position, cards in agenda
        ],
    }
