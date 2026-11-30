from dataclasses import dataclass


@dataclass(frozen=True)
class ComposedCard:
    words: list
    coverage: list


def compose_card(members, default_card=None):
    words = {}
    coverage = []
    for member in members:
        word = member['word']
        words[word] = {'word': word, 'text': member['text'], 'position': member['position']}
        entry = {'request': member['request'], 'word': word}
        card = member.get('card', default_card)
        if card is not None:
            entry['card'] = card
        coverage.append(entry)
    return ComposedCard(sorted(words.values(), key=lambda item: item['position']), coverage)
