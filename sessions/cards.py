from dataclasses import dataclass

from sessions.console_store import BusinessError


@dataclass(frozen=True)
class CardContext:
    card: str
    session: str
    segment: str
    version: str
    session_status: str


def register_cards(connection, session, agenda):
    for segment, _, cards in agenda:
        for position, card in enumerate(cards, start=1):
            existing = connection.execute(
                'SELECT 1 FROM cards WHERE card = ?', (card,)
            ).fetchone()
            if existing:
                raise BusinessError(409, 'card_conflict', card)
            connection.execute(
                '''INSERT INTO cards (card, session, segment, position)
                   VALUES (?, ?, ?, ?)''',
                (card, session, segment, position),
            )


def load_card_context(connection, card):
    row = connection.execute(
        '''SELECT c.card, c.session, c.segment, r.version, r.status AS session_status
           FROM cards c JOIN readings r ON c.session = r.session
           WHERE c.card = ?''',
        (card,),
    ).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_card', card)
    return CardContext(**dict(row))
