from tests.support import ReadingTest, covered


class CarryTests(ReadingTest):
    WORDS = [
        {'word': 'slow', 'text': '慢读', 'position': 1},
        {'word': 'repeat', 'text': '重读', 'position': 2},
    ]

    def open_pair(self, policy=None):
        version = self.publish(words=self.WORDS)['version']
        carry = {'from': 'A', 'to': 'B'}
        if policy is not None:
            carry['policy'] = policy
        return self.console('/open', {
            'session': 'reading', 'version': version,
            'segments': [{'segment': 'chorus', 'cards': ['A', 'B']}],
            'carry': carry,
        })

    def seed(self, native=True):
        self.request('P1', 'A', 'slow')
        self.request('P2', 'A', 'repeat')
        if native:
            self.request('P3', 'B', 'repeat')
        source = self.emit('D-A', 'A')['emission']
        return source

    def read_word(self, number, emission, word, status=200):
        return self.screen('/read-word',
                           {'number': number, 'emission': emission, 'word': word}, status)

    def test_open_returns_carry_policy_and_validates_adjacency(self):
        opened = self.open_pair()
        self.assertEqual(opened['carry_policy'], 'on_accept')
        version = opened['version']
        bad = {
            'session': 'other', 'version': version,
            'segments': [{'segment': 'g', 'cards': ['X', 'Y', 'Z']}],
            'carry': {'from': 'X', 'to': 'Z'},
        }
        self.assertEqual(self.console('/open', bad, 400)['error'], 'invalid_carry')
        cross = {
            'session': 'cross', 'version': version,
            'segments': [
                {'segment': 'g1', 'cards': ['X']},
                {'segment': 'g2', 'cards': ['Y']},
            ],
            'carry': {'from': 'X', 'to': 'Y'},
        }
        self.assertEqual(self.console('/open', cross, 400)['error'], 'invalid_carry')

    def test_on_accept_transfers_unread_word_and_merges_on_target_card(self):
        self.open_pair()
        source = self.seed()
        first = self.read_word('W1', source['emission'], 'slow')
        self.assertEqual(
            [(c['request'], c['card']) for c in first['coverage']], [('P1', 'A')])
        self.assertEqual(self.lookup('P2')['status'], 'pending_read')
        carry = self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'})
        self.assertEqual(carry['status'], 'accepted')
        self.assertEqual(carry['transferred'], ['P2'])
        # idempotent replay keeps the exact accept receipt
        self.assertEqual(
            self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'}), carry)
        # changed parameters on a registered number conflict
        self.assertEqual(
            self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'A'}, 409)['error'],
            'number_conflict')
        # cutoff passed: first confirmation of the other A word is rejected
        self.read_word('W2', source['emission'], 'repeat', 409)
        self.assertEqual(self.close(status=409)['error'], 'unsettled_work')
        target = self.emit('D-B', 'B')['emission']
        self.assertEqual(covered(target), ['P3', 'P2'])
        pairs = {(c['request'], c['card']) for c in target['coverage']}
        self.assertEqual(pairs, {('P3', 'B'), ('P2', 'A')})
        receipt = self.read_word('W3', target['emission'], 'repeat')
        self.assertEqual(receipt['card'], 'B')
        for number in ('P2', 'P3'):
            lookup = self.lookup(number)
            self.assertEqual(lookup['status'], 'fulfilled')
            self.assertEqual(lookup['read'], receipt)
            self.assertEqual(lookup['emission'], target['emission'])
        closed = self.close()
        report = self.report(closed['report'])
        self.assertEqual(report['emissions'], [source, target])
        self.assertEqual(report['carry']['transferred'], ['P2'])
        self.assertEqual(report['carry']['number'], 'T1')

    def test_on_target_keeps_source_readable_until_target_resolves(self):
        self.open_pair(policy='on_target')
        source = self.seed()
        self.read_word('W1', source['emission'], 'slow')
        carry = self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'})
        self.assertEqual(carry['policy'], 'on_target')
        self.assertNotIn('transferred', carry)
        # before B resolves, the source card still accepts reads
        second = self.read_word('W2', source['emission'], 'repeat')
        self.assertEqual(
            [(c['request'], c['card']) for c in second['coverage']], [('P2', 'A')])
        target = self.emit('D-B', 'B')['emission']
        # P2 already read on A, so B only carries its native P3
        self.assertEqual(covered(target), ['P3'])
        # after the target resolved, the cutoff blocks further source reads
        self.read_word('W8', source['emission'], 'repeat', 409)
        self.read_word('W3', target['emission'], 'repeat')
        report = self.report(self.close()['report'])
        self.assertEqual(report['carry']['transferred'], [])
        self.assertEqual(report['requests'][1]['read']['card'], 'A')

    def test_empty_target_resolves_carry_without_emission(self):
        self.open_pair(policy='on_target')
        source = self.seed(native=False)
        # read every source word before B resolves, so nothing transfers and B is empty
        self.read_word('W1', source['emission'], 'slow')
        carry = self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'})
        self.read_word('W2', source['emission'], 'repeat')
        self.assertEqual(carry['policy'], 'on_target')
        result = self.emit('D-B', 'B')
        self.assertEqual(result['status'], 'empty')
        self.assertNotIn('emission', result)
        self.assertEqual(self.history(), [source])
        # empty result still finalizes the carry and clears the way to close
        self.assertEqual(
            self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'})['status'],
            'accepted')
        report = self.report(self.close()['report'])
        self.assertEqual(report['carry']['transferred'], [])
        self.assertEqual([e['card'] for e in report['emissions']], ['A'])

    def test_target_cannot_emit_before_carry_accepted(self):
        self.open_pair()
        self.seed()
        self.assertEqual(self.emit('D-B', 'B', 409)['error'], 'carry_not_accepted')

    def test_ordinary_card_in_carry_session_keeps_fulfilled_semantics(self):
        version = self.publish(words=self.WORDS)['version']
        self.console('/open', {
            'session': 'reading', 'version': version,
            'segments': [
                {'segment': 'g1', 'cards': ['A', 'B']},
                {'segment': 'g2', 'cards': ['C']},
            ],
            'carry': {'from': 'A', 'to': 'B'},
        })
        self.request('P1', 'A', 'slow')
        self.request('P2', 'B', 'repeat')
        self.request('P3', 'C', 'slow')
        ordinary = self.emit('D-C', 'C')['emission']
        # a card outside the carry pair still fulfils without a read receipt
        lookup = self.lookup('P3')
        self.assertEqual(lookup['status'], 'fulfilled')
        self.assertEqual(lookup['emission'], ordinary['emission'])
        self.assertNotIn('read', lookup)
        self.assertEqual(self.close(status=409)['error'], 'unsettled_work')

    def test_restart_preserves_reads_and_completed_carry(self):
        self.open_pair()
        source = self.seed()
        self.read_word('W1', source['emission'], 'slow')
        carry = self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'})
        target = self.emit('D-B', 'B')['emission']
        self.read_word('W3', target['emission'], 'repeat')
        self.restart()
        # screen-side first receipts replay verbatim
        self.assertEqual(
            self.read_word('W1', source['emission'], 'slow'),
            {'number': 'W1', 'card': 'A', 'emission': source['emission'], 'word': 'slow',
             'coverage': [{'request': 'P1', 'card': 'A'}]})
        # carry replays its accept receipt and close succeeds
        self.assertEqual(
            self.console('/carry', {'number': 'T1', 'from': 'A', 'to': 'B'}), carry)
        report = self.report(self.close()['report'])
        self.assertEqual(report['carry']['transferred'], ['P2'])
        self.assertEqual(
            self.screen('/history?session=reading')['emissions'], [source, target])
