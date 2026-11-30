from dataclasses import dataclass

from sessions.console_store import BusinessError


@dataclass(frozen=True)
class WordbookVersion:
    version: str
    proof: str
    words: tuple

    def as_dict(self):
        return {'version': self.version, 'proof': self.proof, 'words': list(self.words)}


def load_wordbook(connection, version):
    head = connection.execute(
        'SELECT proof FROM wordbooks WHERE version = ?', (version,)
    ).fetchone()
    if head is None:
        raise BusinessError(404, 'unknown_version', version)
    words = connection.execute(
        '''SELECT word, text, position FROM words
           WHERE version = ? ORDER BY position''',
        (version,),
    )
    return WordbookVersion(version, head['proof'], tuple(map(dict, words)))


def find_version_word(connection, version, word):
    entry = connection.execute(
        'SELECT word, text, position FROM words WHERE version = ? AND word = ?',
        (version, word),
    ).fetchone()
    if entry is None:
        raise BusinessError(404, 'unknown_word', word)
    return dict(entry)
