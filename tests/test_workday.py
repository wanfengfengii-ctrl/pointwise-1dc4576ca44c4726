import json
from pathlib import Path

from demo import run_workday
from tests.support import ReadingTest, covered, texts


class WorkdayTests(ReadingTest):
    def test_saturday_workday(self):
        root = Path(__file__).resolve().parents[1]
        sample = json.loads((root / 'samples' / 'saturday.json').read_text(encoding='utf-8'))
        result = run_workday(sample, self.console, self.screen)
        self.assertEqual([entry['status'] for entry in result['accepted']], ['accepted'] * 4)
        self.assertEqual(texts(result['preview']), ['重读', '放慢'])
        self.assertEqual(covered(result['preview']), ['P-A', 'P-B', 'P-C'])
        self.assertEqual([entry['status'] for entry in result['edits']], ['withdrawn', 'accepted'])
        expected = [
            {'card': 'K1', 'texts': ['重读'], 'coverage': ['P-B', 'P-C', 'P-D']},
            {'card': 'K2', 'texts': ['放慢'], 'coverage': ['P-E']},
        ]
        actual = [
            {'card': item['card'], 'texts': texts(item), 'coverage': covered(item)}
            for item in result['history']
        ]
        downstream_expected = {
            'P-A': 'withdrawn', 'P-B': 'fulfilled', 'P-C': 'fulfilled',
            'P-D': 'fulfilled', 'P-E': 'fulfilled',
        }
        downstream_actual = {entry['number']: entry['status'] for entry in result['report']['requests']}
        self.assertEqual(actual, expected)
        self.assertEqual(downstream_actual, downstream_expected)
        self.assertEqual([item['emission'] for item in result['dispatches']], result['history'])
        self.assertEqual(result['report']['emissions'], result['history'])
        self.assertEqual({entry['number']: entry for entry in result['requests']},
                         {entry['number']: entry for entry in result['report']['requests']})
        self.restart()
        self.assertEqual(self.report(result['closed']['report']), result['report'])
        self.assertEqual(self.history('riverbank'), result['history'])
        evidence = {
            'case_id': 'n4',
            'input': sample,
            'expected': expected,
            'actual': actual,
            'downstream_expected': downstream_expected,
            'downstream_actual': downstream_actual,
            'code_paths': [
                'requests/membership.py', 'requests/dispatch.py', 'display/compose.py',
                'display/emit.py', 'review/reconcile.py', 'review/report.py',
            ],
            'oracle': '按样例逐笔划掉 P-A，手工按封存词序合并 K1 的 P-B、P-C、P-D，K2 保留 P-E，再逐笔比对报告。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, separators=(',', ':')))
