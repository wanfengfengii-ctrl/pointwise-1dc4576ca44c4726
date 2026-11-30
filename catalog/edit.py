from dataclasses import dataclass

from sessions.console_store import BusinessError, identifier


@dataclass(frozen=True)
class ProofDraft:
    proof: str
    words: tuple


def prepare_proof(proof, words):
    identifier(proof, 'proof')
    if not isinstance(words, list) or not words:
        raise BusinessError(400, 'invalid_proof', 'words must be a nonempty list')
    entries = []
    for entry in words:
        if not isinstance(entry, dict) or entry.keys() != {'word', 'text', 'position'}:
            raise BusinessError(400, 'invalid_word', 'expected word, text and position')
        identifier(entry['word'], 'word')
        text = entry['text']
        if not isinstance(text, str) or not text.strip():
            raise BusinessError(400, 'invalid_word', 'text must be nonblank')
        entries.append(dict(entry))
    return ProofDraft(proof, tuple(entries))
