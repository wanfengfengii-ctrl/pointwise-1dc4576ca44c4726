from dataclasses import dataclass


@dataclass(frozen=True)
class ComposedCard:
    words: list
    coverage: list


def compose_card(members):
    words = {}
    coverage = []
    for member in members:
        word = member['word']
        words[word] = {'word': word, 'text': member['text'], 'position': member['position']}
        coverage.append({'request': member['request'], 'word': word})
    return ComposedCard(sorted(words.values(), key=lambda item: item['position']), coverage)
