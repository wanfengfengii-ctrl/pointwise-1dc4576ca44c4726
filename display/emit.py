from display.attempts import (
    AttemptConflict, attempt_outcome, delivery_signature, find_attempt, record_lit_attempt,
)
from display.compose import compose_card
from display.history import load_card_emission, store_emission


def emit_card(store, envelope):
    signature = delivery_signature(envelope)
    with store.write() as connection:
        prior = find_attempt(connection, envelope, signature)
        if prior is not None:
            return attempt_outcome(connection, prior)
        binding = connection.execute(
            'SELECT card FROM attempts WHERE dispatch = ? LIMIT 1', (envelope['dispatch'],)
        ).fetchone()
        if binding is not None and binding['card'] != envelope['card']:
            raise AttemptConflict('dispatch already binds a different card')
        record = load_card_emission(connection, envelope['card'])
        if record is None:
            default_card = envelope['card'] if any('card' in m for m in envelope['members']) else None
            record = store_emission(
                connection, envelope, compose_card(envelope['members'], default_card),
            )
        elif record.session != envelope['session'] or record.version != envelope['version']:
            raise AttemptConflict('card already binds a different session or version')
        settled = record_lit_attempt(connection, envelope, signature, record)
        return attempt_outcome(connection, settled)
