from tests.support import ReadingTest, WORDS, texts


class SessionTests(ReadingTest):
    def test_frozen_wordbook_survives_new_publication(self):
        first = self.publish('v1')
        opened = self.open('reading', first['version'], 'A', 'B')
        second = self.publish('v2', [
            {'word': 'slow', 'text': '稍慢', 'position': 1},
            {'word': 'repeat', 'text': '再读', 'position': 2},
        ])
        self.assertEqual(opened['segments'], [
            {'segment': 'segment-1', 'cards': ['A'], 'position': 1},
            {'segment': 'segment-2', 'cards': ['B'], 'position': 2},
        ])
        self.assertNotEqual(first['version'], second['version'])
        self.assertEqual(self.console('/wordbook?version=V-v1')['words'], WORDS)
        self.request('P1', 'A', 'slow')
        self.request('P2', 'A', 'repeat')
        preview = self.preview('A')
        self.assertEqual(preview['version'], first['version'])
        self.assertEqual(texts(preview), ['重读', '放慢'])
        self.assertEqual(texts(self.emit('E1', 'A')['emission']), ['重读', '放慢'])

    def test_invalid_proof_does_not_seal(self):
        self.assertEqual(self.publish('wrong-order', list(reversed(WORDS)), 400)['error'], 'invalid_word_order')
        duplicate = [WORDS[0], {**WORDS[0], 'position': 3}]
        self.assertEqual(self.publish('duplicate', duplicate, 400)['error'], 'invalid_word_order')
        same_position = [WORDS[0], {**WORDS[1], 'position': 1}]
        self.assertEqual(self.publish('same-position', same_position, 400)['error'], 'invalid_word_order')
        for proof in ('wrong-order', 'duplicate', 'same-position'):
            with self.subTest(proof=proof):
                self.assertEqual(self.console(f'/wordbook?version=V-{proof}', status=404)['error'], 'unknown_version')
        self.assertEqual(self.publish('wrong-order')['version'], 'V-wrong-order')
        self.assertEqual(self.publish('wrong-order')['version'], 'V-wrong-order')
        self.assertEqual(self.publish('wrong-order', [WORDS[0]], 409)['error'], 'proof_conflict')
        self.assertEqual(self.console('/wordbook?version=V-wrong-order')['words'], WORDS)

    def test_open_conflict_rolls_back_agenda(self):
        self.assertEqual(self.open('reading', 'V-missing', 'A', status=404)['error'], 'unknown_version')
        self.assertEqual(self.preview('A', 404)['error'], 'unknown_card')
        version = self.publish()['version']
        self.open('reading', version, 'A')
        self.assertEqual(self.open('reading', version, 'B', status=409)['error'], 'session_conflict')
        self.assertEqual(self.open('other', version, 'C', 'A', status=409)['error'], 'card_conflict')
        for card in ('B', 'C'):
            self.assertEqual(self.preview(card, 404)['error'], 'unknown_card')
        self.assertEqual(self.open('other', version, 'C')['status'], 'open')

    def test_restart_preserves_binding_and_published_versions(self):
        first = self.prepare('A')['version']
        latest = self.publish('later', [{'word': 'slow', 'text': '慢一些', 'position': 7}])['version']
        self.request('P1', 'A', 'slow')
        self.restart()
        self.assertEqual(self.console('/wordbook?version=' + latest)['words'][0]['text'], '慢一些')
        self.assertEqual(self.console('/wordbook?version=' + first)['words'], WORDS)
        preview = self.preview('A')
        self.assertEqual((preview['version'], texts(preview)), (first, ['放慢']))
        self.assertEqual(self.lookup('P1')['status'], 'accepted')
