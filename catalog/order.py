from catalog.edit import ProofDraft
from sessions.console_store import BusinessError


class WordOrderError(BusinessError):
    def __init__(self, detail):
        super().__init__(400, 'invalid_word_order', detail)


def validate_word_order(draft: ProofDraft):
    seen = set()
    previous = 0
    for entry in draft.words:
        position = entry['position']
        if type(position) is not int or not previous < position <= 2**63 - 1:
            raise WordOrderError('positions must increase as positive integers')
        if entry['word'] in seen:
            raise WordOrderError('word identifiers must be unique within a version')
        seen.add(entry['word'])
        previous = position
    return draft.words
