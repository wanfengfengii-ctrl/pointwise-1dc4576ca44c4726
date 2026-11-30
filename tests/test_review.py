from concurrent.futures import ThreadPoolExecutor

from tests.support import ReadingTest, covered


class ReviewTests(ReadingTest):
    def test_waiting_card_does_not_block_other_card_and_report_uses_screen_order(self):
        self.prepare('A', 'B')
        self.request('P1', 'A', 'slow')
        self.request('P2', 'B', 'repeat')
        first = self.schedule.arrange('D-A', 'before', pause=True)
        self.schedule.arrange('D-B', 'after')
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(self.emit, 'D-A', 'A')
            try:
                self.assertTrue(first.arrived.wait(5))
                pending = self.close(status=409)
                self.assertEqual(pending['error'], 'unsettled_work')
                self.assertNotIn('report', pending)
                self.assertEqual(self.report('R-close-reading', 404)['error'], 'unknown_report')
                self.assertEqual(self.emit('D-B', 'B', 202)['status'], 'pending')
                self.assertEqual([item['card'] for item in self.history()], ['B'])
            finally:
                first.release.set()
            a = future.result(timeout=10)['emission']
        b = self.lookup('D-B')['emission']
        receipt = self.close()
        frozen = self.report(receipt['report'])
        self.assertEqual([item['card'] for item in frozen['emissions']], ['B', 'A'])
        self.assertEqual(frozen['emissions'], [b, a])
        self.assertEqual(self.history(), frozen['emissions'])
        self.assertEqual([covered(item) for item in frozen['emissions']], [['P2'], ['P1']])
        self.assertEqual([item['emission'] for item in frozen['requests']], [a['emission'], b['emission']])
        self.restart()
        self.assertEqual(self.close(), receipt)
        self.assertEqual(self.report(receipt['report']), frozen)

    def test_active_request_blocks_close_without_pending_attempt(self):
        self.prepare('A', 'B')
        self.request('P', 'A', 'repeat')
        self.assertEqual(self.close(status=409)['error'], 'unsettled_work')
        self.assertEqual(self.report('R-close-reading', 404)['error'], 'unknown_report')
        self.withdraw('W', 'P')
        self.assertEqual(self.emit('D', 'A')['status'], 'empty')
        receipt = self.close()
        self.assertEqual(receipt['status'], 'closed')
        self.assertEqual(self.request('new', 'B', 'slow', 409)['error'], 'session_closed')
        self.assertEqual(self.close('close-reading', 'other', 409)['error'], 'number_conflict')
        self.assertEqual(self.close('different', status=409)['error'], 'session_closed')
        frozen = self.report(receipt['report'])
        self.assertEqual(frozen['emissions'], [])
        self.assertEqual([item['status'] for item in frozen['requests']], ['withdrawn'])
        self.assertEqual([item['number'] for item in frozen['withdrawals']], ['W'])

    def test_unknown_report(self):
        self.prepare('A')
        self.assertEqual(self.report('R-missing', 404)['error'], 'unknown_report')
