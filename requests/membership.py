from dataclasses import dataclass

from catalog.versions import load_wordbook
from display.compose import compose_card
from sessions.cards import CardContext, load_card_context
from sessions.console_store import identifier


@dataclass(frozen=True)
class MemberSelection:
    context: CardContext
    members: list


def read_card_gate(connection, card):
    row = connection.execute(
        '''SELECT EXISTS(SELECT 1 FROM confirmed_emissions WHERE card = ?) AS lit,
                  EXISTS(SELECT 1 FROM dispatches WHERE card = ? AND status = 'pending') AS busy''',
        (card, card),
    ).fetchone()
    if row['lit']:
        return 'lit'
    return 'pending' if row['busy'] else 'editable'


def select_effective_members(connection, card):
    context = load_card_context(connection, card)
    book = load_wordbook(connection, context.version)
    words_by_id = {entry['word']: entry for entry in book.words}
    rows = connection.execute(
        '''SELECT r.number, r.word FROM requests r
           JOIN operations o ON o.number = r.number
           LEFT JOIN covered_requests c ON c.request = r.number
           WHERE r.card = ? AND r.status = 'accepted' AND c.request IS NULL
           ORDER BY o.seq''',
        (card,),
    )
    members = [{'request': row['number'], **words_by_id[row['word']]} for row in rows]
    return MemberSelection(context, members)


def preview_card(store, card):
    identifier(card, 'card')
    with store.read() as connection:
        selection = select_effective_members(connection, card)
        gate = read_card_gate(connection, card)
    composed = compose_card(selection.members)
    return {
        'status': 'preview',
        'card': card,
        'version': selection.context.version,
        'gate': gate,
        'words': composed.words,
        'coverage': composed.coverage,
    }
