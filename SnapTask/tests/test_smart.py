import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from action_model import MODEL_PATH
from smart_extract import smart_extract


class SmartExtraction(unittest.TestCase):
    def test_separates_actions_and_leaves_relative_date_for_review(self):
        notice = '本周五发布模拟题；下周一 18:00 前上传一页提纲；周三 14:30 到图书馆 302 参加项目讨论。'
        items = smart_extract(notice)
        self.assertEqual([(i['title'], i['date'], i['time'], i['location']) for i in items],
                         [('上传一页提纲', '', '18:00', ''), ('参加项目讨论', '', '14:30', '图书馆 302')])

    def test_rejects_invented_fields_and_cross_task_evidence(self):
        notice = 'Submit outline by 2026-12-08 at 18:00 HKT\nAttend a meeting\nVenue: Library 302'
        records = {'tasks': [{'line': 1, 'kind': 'submit', 'title': 'Invented title', 'place': 'Library 302'},
                             {'line': 2, 'kind': 'attend', 'title': 'Attend a meeting', 'place': 'Wrong building'}]}
        first, second = smart_extract(notice, lambda _: json.dumps(records))
        self.assertIn('Submit outline', first['title'])
        self.assertEqual((first['date'], first['time'], first['timezone'], first['location']),
                         ('2026-12-08', '18:00', 'HKT', ''))
        self.assertEqual((second['date'], second['location']), ('', 'Library 302'))

    def test_ambiguous_time_and_invalid_model_output(self):
        notice = 'Attend class on 2026-12-08 at 14:00 or 4 pm HKT'
        self.assertEqual(smart_extract(notice)[0]['time'], '')
        with self.assertRaises(ValueError):
            smart_extract(notice, lambda _: 'invalid')

    def test_bundled_model_runs_without_network_or_child_process(self):
        notice = ('The slides will be released on Friday. '
                  'Submit your project outline by December 15, 2026 at 6 pm HKT. '
                  'Attend the group discussion on December 17, 2026 at 14:30 HKT in Library 302.')
        with patch('socket.socket', side_effect=AssertionError('Network used')), \
             patch('subprocess.Popen', side_effect=AssertionError('Child process started')):
            items = smart_extract(notice)
        self.assertEqual([(t['date'], t['time'], t['location']) for t in items],
                         [('2026-12-15', '18:00', ''), ('2026-12-17', '14:30', 'Library 302')])
        self.assertLess(MODEL_PATH.stat().st_size, 100_000)

    def test_announcements_headings_and_negations_do_not_create_tasks(self):
        notice = ('Research Methods Seminar\nThe portal will be unavailable for maintenance. '
                  'Don’t register twice.\n下週舉行講座，地點另行通知。\n老師將於星期五收集問卷。\n'
                  '无需提交报告。')
        self.assertEqual(smart_extract(notice), [])

    def test_conventional_deadline_and_traditional_chinese(self):
        notice = ('Registration closes on January 8, 2027.\n'
                  '請於星期三補交功課。\n請到圖書館 302 出席講座。\n請攜帶有效證件。')
        items = smart_extract(notice)
        self.assertEqual([t['kind'] for t in items], ['报名截止', '提交截止', '活动时间', '其他事项'])
        self.assertEqual(items[0]['date'], '2027-01-08')
        self.assertEqual(items[1]['date'], '')
        self.assertEqual(items[2]['location'], '圖書館 302')

    def test_two_actions_separated_by_comma(self):
        items = smart_extract('Please submit your poster by 6 pm, then attend the briefing in Room 201.')
        self.assertEqual([(t['kind'], t['time'], t['location']) for t in items],
                         [('提交截止', '18:00', ''), ('活动时间', '', 'Room 201')])
