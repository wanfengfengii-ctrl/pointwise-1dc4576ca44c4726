from concurrent.futures import ThreadPoolExecutor

from tests.support import ReadingTest, covered, texts


class RecoveryTests(ReadingTest):
    def test_lost_reply_after_preview_edit(self):
        self.prepare('A', 'B')
        self.request('P1', 'A', 'slow')
        self.assertEqual(texts(self.preview('A')), ['放慢'])
        self.assertEqual(self.withdraw('W1', 'P1')['status'], 'withdrawn')
        self.assertEqual(self.request('P2', 'A', 'repeat')['status'], 'accepted')
        drop = self.schedule.arrange('D1', 'after')
        uncertain = self.emit('D1', 'A', 202)
        self.assertTrue(drop.arrived.is_set())
        self.assertNotIn('emission', uncertain)
        self.assertEqual(self.lookup('P2')['status'], 'accepted')
        self.restart()
        self.assertEqual(self.emit('D1', 'B', 409)['error'], 'number_conflict')
        result = self.lookup('D1')
        actual_history = self.history()
        p1, p2 = self.lookup('P1'), self.lookup('P2')
        with self.subTest(observation='screen'):
            self.assertEqual(
                [(texts(item), covered(item)) for item in actual_history],
                [(['重读'], ['P2'])], 'N6_LIVE_RESULT_MISMATCH screen',
            )
        with self.subTest(observation='lookup'):
            self.assertEqual(
                (p1['status'], p2['status'], p2.get('emission'), result.get('emission')),
                ('withdrawn', 'fulfilled', 'E-1', actual_history[0] if actual_history else None),
                'N6_LIVE_RESULT_MISMATCH lookup',
            )
        self.assertEqual(self.emit('D1', 'A'), result)
        self.assertEqual(self.screen('/deliver', drop.envelope), {
            'status': 'lit', 'attempt': drop.envelope['attempt'], 'emission': actual_history[0],
        })
        self.assertEqual(self.history(), actual_history)
        frozen = self.report(self.close()['report'])
        self.assertEqual(frozen['emissions'], actual_history)
        self.assertEqual(frozen['requests'], [p1, p2])

    def test_same_word_not_same_coverage(self):
        self.prepare('both', 'only-first')
        self.request('P1', 'both', 'repeat')
        self.request('P2', 'both', 'repeat')
        first_live = self.emit('D-both', 'both')['emission']
        self.assertEqual(covered(first_live), ['P1', 'P2'])
        self.assertEqual(self.lookup('P1')['emission'], first_live['emission'])
        self.assertEqual(self.lookup('P2')['emission'], first_live['emission'])
        self.request('P3', 'only-first', 'repeat')
        self.schedule.arrange('D-one', 'after')
        self.emit('D-one', 'only-first', 202)
        deferred = self.request('P4', 'only-first', 'repeat', 202)
        withdrawal = self.withdraw('W3', 'P3', 202)
        self.assertEqual((deferred['status'], withdrawal['status']), ('pending', 'pending'))
        self.assertEqual(self.lookup('P4', 202), deferred)
        self.assertEqual(self.lookup('W3', 202), withdrawal)
        self.assertEqual(self.lookup('P3')['status'], 'accepted')
        self.restart()
        second_live = self.lookup('D-one')['emission']
        self.assertEqual(first_live['words'], second_live['words'])
        self.assertEqual(covered(second_live), ['P3'])
        self.assertEqual(self.lookup('P3')['emission'], second_live['emission'])
        late = {'kind': 'request', 'number': 'P4', 'card': 'only-first', 'word': 'repeat',
                'status': 'rejected', 'reason': 'card_already_lit'}
        self.assertEqual(self.lookup('P4'), late, 'N6_COVERAGE_MISMATCH late same-word request')
        self.assertEqual(self.request('P4', 'only-first', 'repeat'), late)
        self.assertEqual(self.lookup('W3')['reason'], 'already_displayed')
        frozen = self.report(self.close()['report'])
        self.assertEqual(frozen['emissions'], [first_live, second_live])
        self.assertEqual(frozen['requests'][-1], late)

    def test_confirm_unlit_then_retry_while_old_delivery_arrives(self):
        self.prepare('A', 'B')
        self.request('P1', 'A', 'slow')
        old = self.schedule.arrange('D1', 'before')
        self.assertEqual(self.emit('D1', 'A', 202)['status'], 'pending')
        self.assertTrue(old.arrived.is_set())
        self.assertEqual(self.history(), [])
        self.assertEqual(self.emit('another', 'A', 409)['error'], 'card_busy')
        self.assertEqual(self.withdraw('W1', 'P1', 202)['status'], 'pending')
        self.assertEqual(self.request('P2', 'A', 'repeat', 202)['status'], 'pending')
        self.assertEqual(self.request('P3', 'A', 'slow', 202)['status'], 'pending')
        self.assertEqual(self.withdraw('W3', 'P3', 202)['status'], 'pending')
        self.assertEqual(covered(self.preview('A')), ['P1'])
        self.restart()
        self.assertEqual(self.lookup('D1')['status'], 'retryable')
        self.assertEqual(self.lookup('W1')['status'], 'withdrawn')
        self.assertEqual(self.lookup('P1')['status'], 'withdrawn')
        self.assertEqual(self.lookup('P2')['status'], 'accepted')
        self.assertEqual(self.lookup('W3')['status'], 'withdrawn')
        self.assertEqual(self.lookup('P3')['status'], 'withdrawn')
        self.restart()
        retry = self.schedule.arrange('D1', 'before', pause=True)
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(self.emit, 'D1', 'A')
            try:
                self.assertTrue(retry.arrived.wait(5))
                self.assertGreater(retry.envelope['attempt'], old.envelope['attempt'])
                altered = {**old.envelope, 'members': retry.envelope['members']}
                self.assertEqual(self.screen('/deliver', altered, 409)['error'], 'attempt_conflict')
                late = self.screen('/deliver', old.envelope)
                self.assertEqual(late, {'status': 'not_lit', 'attempt': old.envelope['attempt']})
                self.assertEqual(self.history(), [])
            finally:
                retry.release.set()
            new = future.result(timeout=10)['emission']
        self.assertEqual((texts(new), covered(new)), (['重读'], ['P2']))
        self.assertEqual(self.history(), [new])
        self.assertEqual(self.lookup('P2')['emission'], new['emission'])
        self.assertEqual(self.screen('/settle', old.envelope), late)
        self.assertEqual(self.screen('/deliver', old.envelope), late)
        self.assertEqual(self.history(), [new])
        self.assertEqual(self.report(self.close()['report'])['emissions'], [new])
