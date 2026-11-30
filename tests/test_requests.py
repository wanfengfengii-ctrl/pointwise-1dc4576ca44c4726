from tests.support import ReadingTest, covered, texts


class RequestTests(ReadingTest):
    def test_cross_version_word_is_not_admitted(self):
        self.prepare('A')
        self.publish('other', [{'word': 'pause', 'text': '停顿', 'position': 1}])
        self.request('P0', 'A', 'slow')
        before = self.preview('A')
        self.assertEqual(self.request('P1', 'A', 'pause', 404)['error'], 'unknown_word')
        self.assertEqual(self.lookup('P1', 404)['error'], 'unknown_number')
        self.assertEqual(self.preview('A'), before)

    def test_reverse_order_and_duplicate_word_keep_individual_requests(self):
        self.prepare('A')
        self.request('P1', 'A', 'slow')
        self.request('P2', 'A', 'repeat')
        self.request('P3', 'A', 'repeat')
        preview = self.preview('A')
        self.assertEqual(texts(preview), ['重读', '放慢'])
        self.assertEqual([entry['position'] for entry in preview['words']], [1, 2])
        self.assertEqual(covered(preview), ['P1', 'P2', 'P3'])
        for number in ('P1', 'P2', 'P3'):
            with self.subTest(number=number):
                self.assertEqual(self.lookup(number)['status'], 'accepted')
        self.withdraw('W2', 'P2')
        self.assertEqual(covered(self.preview('A')), ['P1', 'P3'])
        self.assertEqual(texts(self.preview('A')), ['重读', '放慢'])

    def test_repeat_identity_checks_kind_card_and_parameters(self):
        self.prepare('A', 'B')
        original = self.request('P', 'A', 'slow')
        self.assertEqual(self.request('P', 'A', 'slow'), original)
        self.assertEqual(self.request('P', 'A', 'repeat', 409)['error'], 'number_conflict')
        self.assertEqual(self.request('P', 'B', 'slow', 409)['error'], 'number_conflict')
        self.assertEqual(self.withdraw('P', 'P', 409)['error'], 'number_conflict')
        self.assertEqual(covered(self.preview('A')), ['P'])
        self.assertEqual(covered(self.preview('B')), [])
        withdrawn = self.withdraw('W', 'P')
        self.assertEqual(self.withdraw('W', 'P'), withdrawn)
        self.assertEqual(self.withdraw('W', 'other', 409)['error'], 'number_conflict')
        self.assertEqual(self.lookup('W'), withdrawn)
        self.assertEqual(self.lookup('P')['status'], 'withdrawn')

    def test_unknown_original_number(self):
        self.prepare('A')
        self.assertEqual(self.lookup('missing', 404)['error'], 'unknown_number')
        self.assertEqual(self.withdraw('W', 'missing', 404)['error'], 'unknown_request')
        self.assertEqual(self.lookup('W', 404)['error'], 'unknown_number')
