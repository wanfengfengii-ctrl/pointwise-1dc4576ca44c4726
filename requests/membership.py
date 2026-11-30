from dataclasses import dataclass

from catalog.versions import load_wordbook
from display.compose import compose_card
from sessions.cards import CardContext, load_card_context
from sessions.carry_policy import find_card_carry, read_carry_application, read_carry_policy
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


def _native_members(connection, card, words_by_id):
    rows = connection.execute(
        '''SELECT r.number, r.word FROM requests r
           JOIN operations o ON o.number = r.number
           LEFT JOIN covered_requests c ON c.request = r.number
           WHERE r.card = ? AND r.status = 'accepted' AND c.request IS NULL
           ORDER BY o.seq''',
        (card,),
    )
    return [{'request': row['number'], **words_by_id[row['word']]} for row in rows]


def _carry_transfer(connection, card, context, words_by_id):
    policy = read_carry_policy(connection, context.session)
    if policy is None or policy['to_card'] != card:
        return None
    application = find_card_carry(connection, context.session, card)
    if application is None or application['status'] == 'pending':
        return None
    rows = connection.execute(
        '''SELECT r.number, r.word FROM requests r
           JOIN operations o ON o.number = r.number
           WHERE r.card = ? AND r.status = 'accepted'
           ORDER BY o.seq''',
        (policy['from_card'],),
    )
    accepted = {row['number']: row['word'] for row in rows}
    transferred_numbers = read_carry_application(
        connection, application['number'])['transferred']
    transferred = []
    for number in transferred_numbers or []:
        word = accepted.get(number)
        if word is None:
            continue
        transferred.append({
            'request': number,
            'card': policy['from_card'],
            **words_by_id[word],
        })
    return transferred


def select_effective_members(connection, card):
    context = load_card_context(connection, card)
    book = load_wordbook(connection, context.version)
    words_by_id = {entry['word']: entry for entry in book.words}
    members = _native_members(connection, card, words_by_id)
    transferred = _carry_transfer(connection, card, context, words_by_id)
    if transferred:
        members.extend(transferred)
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
