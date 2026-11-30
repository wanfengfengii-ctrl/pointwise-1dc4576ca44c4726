from tests.support import ReadingTest, covered, texts


class DisplayTests(ReadingTest):
    def test_preview_then_edit(self):
        self.prepare('A')
        self.assertEqual(self.request('P1', 'A', 'slow')['status'], 'accepted')
        self.assertEqual(texts(self.preview('A')), ['放慢'])
        self.assertEqual(self.withdraw('W1', 'P1')['status'], 'withdrawn')
        self.assertEqual(self.request('P2', 'A', 'repeat')['status'], 'accepted')
        result = self.emit('D1', 'A')
        emission = result['emission']
        self.assertEqual((texts(emission), covered(emission)), (['重读'], ['P2']))
        self.assertEqual(self.history(), [emission])
        self.assertEqual(self.screen('/emission?emission=' + emission['emission']), emission)
        self.assertEqual(self.lookup('P1')['status'], 'withdrawn')
        self.assertEqual(self.lookup('P2')['emission'], emission['emission'])
        self.assertEqual(self.lookup('P2')['status'], 'fulfilled')
        self.assertEqual(self.request('P3', 'A', 'repeat', 409)['error'], 'card_already_lit')
        self.assertEqual(self.withdraw('W2', 'P2', 409)['error'], 'already_displayed')
        self.assertEqual(self.emit('D2', 'A')['emission'], emission)
        self.assertEqual(self.history(), [emission])

    def test_empty_card_leaves_no_display_receipt(self):
        self.prepare('A')
        self.request('P1', 'A', 'slow')
        self.withdraw('W1', 'P1')
        preview = self.preview('A')
        self.assertEqual((preview['words'], preview['coverage']), ([], []))
        empty = self.emit('D-empty', 'A')
        self.assertEqual(empty, {'kind': 'emit', 'number': 'D-empty', 'card': 'A', 'status': 'empty'})
        self.assertEqual(self.history(), [])
        self.assertEqual(self.lookup('D-empty'), empty)
        self.assertEqual(self.screen('/emission?emission=E-1', status=404)['error'], 'unknown_emission')
        self.request('P2', 'A', 'repeat')
        self.assertEqual(self.emit('D-empty', 'A'), empty)
        self.assertEqual(self.history(), [])
        self.assertEqual(covered(self.emit('D-live', 'A')['emission']), ['P2'])
