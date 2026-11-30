from sessions.console_store import BusinessError, identifier


def validate_segments(segments):
    if not isinstance(segments, list) or not segments:
        raise BusinessError(400, 'invalid_segments', 'segments must be a nonempty list')
    agenda = []
    segment_names = set()
    card_names = set()
    for position, entry in enumerate(segments, start=1):
        if not isinstance(entry, dict) or entry.keys() != {'segment', 'cards'}:
            raise BusinessError(400, 'invalid_segments', 'expected segment and cards')
        name = identifier(entry['segment'], 'segment')
        cards = entry['cards']
        if name in segment_names or not isinstance(cards, list) or not cards:
            raise BusinessError(400, 'invalid_segments', 'duplicate segment or empty card list')
        segment_names.add(name)
        for card in cards:
            identifier(card, 'card')
            if card in card_names:
                raise BusinessError(400, 'invalid_segments', 'duplicate card')
            card_names.add(card)
        agenda.append((name, position, tuple(cards)))
    return agenda


def register_segments(connection, session, agenda):
    connection.executemany(
        'INSERT INTO segments (session, segment, position) VALUES (?, ?, ?)',
        [(session, name, position) for name, position, _ in agenda],
    )
