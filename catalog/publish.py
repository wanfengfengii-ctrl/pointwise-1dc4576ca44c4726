from catalog.edit import prepare_proof
from catalog.order import validate_word_order
from catalog.versions import load_wordbook
from sessions.console_store import BusinessError


def publish_wordbook(store, proof, words):
    draft = prepare_proof(proof, words)
    entries = validate_word_order(draft)
    version = f'V-{draft.proof}'
    with store.write() as connection:
        exists = connection.execute(
            'SELECT 1 FROM wordbooks WHERE version = ?', (version,)
        ).fetchone()
        if exists:
            if load_wordbook(connection, version).words != entries:
                raise BusinessError(409, 'proof_conflict', 'proof already sealed')
        else:
            connection.execute(
                'INSERT INTO wordbooks (version, proof) VALUES (?, ?)',
                (version, draft.proof),
            )
            connection.executemany(
                '''INSERT INTO words (version, word, text, position)
                   VALUES (?, ?, ?, ?)''',
                [(version, item['word'], item['text'], item['position']) for item in entries],
            )
    return {'status': 'published', 'version': version, 'proof': draft.proof}
