import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import Store, exact_date, exact_time, extracted_time, local_extract, parse_stamp, select_ocr_text, stamp
from smart_extract import smart_extract

T = datetime(2026, 11, 20, 10, 0, tzinfo=timezone(timedelta(hours=8)))


class PersistenceAndReminders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def task(self, **kw):
        values = {"title": "提交项目", "kind": "提交截止", "due_at": stamp(T + timedelta(hours=1)),
                  "reminder_at": stamp(T), "notes": "检查附件"}
        values.update(kw)
        return self.store.save_task(values)

    def test_reminder_restart_snooze_complete(self):
        tid = self.task()
        self.assertEqual(self.store.due_reminders(T - timedelta(seconds=1)), [])
        self.assertEqual([x["id"] for x in self.store.due_reminders(T)], [tid])
        self.store.mark_delivered([tid], T)
        self.store.db.close()
        self.store = Store(self.tmp.name)
        self.assertEqual(self.store.due_reminders(T + timedelta(minutes=1)), [])
        self.store.snooze([tid], 10, T)
        self.assertEqual(self.store.due_reminders(T + timedelta(minutes=9)), [])
        self.assertEqual(len(self.store.due_reminders(T + timedelta(minutes=10))), 1)
        self.store.complete(tid)
        self.assertEqual(self.store.due_reminders(T + timedelta(days=10)), [])

    def test_missed_reminder_catches_up(self):
        self.task()
        self.store.db.close()
        self.store = Store(self.tmp.name)
        self.assertEqual(len(self.store.due_reminders(T + timedelta(days=2))), 1)

    def test_editing_notes_does_not_repeat_notification(self):
        tid = self.task()
        self.store.mark_delivered([tid], T)
        row = self.store.get(tid)
        row["notes"] = "改过的备注"
        self.store.save_task(row)
        self.assertEqual(self.store.due_reminders(T), [])
        row["reminder_at"] = stamp(T + timedelta(minutes=20))
        self.store.save_task(row)
        self.assertEqual(len(self.store.due_reminders(T + timedelta(minutes=20))), 1)

    def test_unconfirmed_dates_and_timezone(self):
        tid = self.task(due_at=None, reminder_at=None)
        self.assertEqual(self.store.due_reminders(T), [])
        self.assertIsNone(self.store.get(tid)["due_at"])
        self.assertEqual(parse_stamp(stamp(T)), T)
        with self.assertRaises(ValueError):
            self.task(due_at=None)
        with self.assertRaises(ValueError):
            self.task(title="  ")

    def test_export_settings_and_delete(self):
        tid = self.task()
        self.assertIn("检查附件", self.store.export_text())
        self.store.save_settings({"sound": True})
        self.assertTrue(self.store.settings()["sound"])
        with self.assertRaises(ValueError):
            self.store.save_settings({"api_key": "do-not-store"})
        self.store.delete(tid)
        self.assertIsNone(self.store.get(tid))

    def test_upgrade_preserves_tasks_and_removes_legacy_connection(self):
        ident = self.task()
        with self.store.db:
            for key, value in {'font_size': 15, 'api_base': 'https://example.invalid', 'protected_key': 'old'}.items():
                self.store.db.execute('INSERT INTO settings VALUES (?, ?)', (key, json.dumps(value)))
        self.store.db.close()
        self.store = Store(self.tmp.name)
        self.assertIsNotNone(self.store.get(ident))
        self.assertEqual(self.store.settings()['text_size'], 'large')
        self.assertIsNone(self.store.settings()['mode'])
        self.assertNotIn('api_base', self.store.settings())
        self.assertNotIn('protected_key', self.store.settings())


class Extraction(unittest.TestCase):
    CAMPUS_NOTICE = (
        '書院提醒已於網上登記出席「研習營」的同學：\n\n'
        '日 期：28/11/2026（星 期 六）\n'
        '時 間：上午十一時三十分至下午一時\n'
        '地 點：大學活動室'
    )

    def test_explicit_dates_only(self):
        self.assertEqual(exact_date("2026年11月27日"), "2026-11-27")
        self.assertEqual(exact_date("November 27, 2026"), "2026-11-27")
        self.assertEqual(exact_date("Nov 27 2026"), "2026-11-27")
        self.assertEqual(exact_date("11月27日"), "")
        self.assertEqual(exact_date("2026-02-30"), "")
        self.assertEqual(exact_time("5:00pm EST"), "17:00")
        self.assertEqual(exact_time("下午2：30"), "14:30")
        self.assertEqual(exact_time("25:99"), "")

    def test_separate_milestones_no_invented_time(self):
        result = local_extract("Python工作坊\n报名截止：2026年11月20日18:00 HKT\n活动时间：2026年11月25日14:00\n提交截止：11月27日")
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual(result["items"][0]["kind"], "报名截止")
        self.assertEqual(result["items"][1]["kind"], "活动时间")
        self.assertEqual(result["items"][2]["date"], "")
        self.assertEqual(result["items"][2]["time"], "")

    def test_screenshot_time_without_a_title(self):
        item = local_extract('时 间： 2026 年 1 1 月 26 日 14：30')['items'][0]
        self.assertEqual(item['date'], '2026-11-26')
        self.assertEqual(item['time'], '14:30')
        self.assertEqual(item['title'], 'Task to review')
        self.assertEqual(item['evidence'], '时 间： 2026 年 1 1 月 26 日 14：30')

    def test_source_timezones_preserve_instant_and_do_not_guess_cst(self):
        item = local_extract('Workshop\nEvent: 2026-11-25 18:00 UTC+05:30')['items'][0]
        self.assertEqual(stamp(extracted_time(item)), '2026-11-25T12:30:00+00:00')
        self.assertIsNone(extracted_time(dict(item, timezone='CST')))
        self.assertEqual(exact_time('UTC+05:30'), '')

    def test_traditional_chinese_notice_combines_fields_in_both_modes(self):
        for result in (local_extract(self.CAMPUS_NOTICE)['items'], smart_extract(self.CAMPUS_NOTICE)):
            self.assertEqual(len(result), 1)
            item = result[0]
            self.assertEqual((item['title'], item['date'], item['time'], item['end_time'], item['location'], item['kind']),
                             ('研習營', '2026-11-28', '11:30', '13:00', '大學活動室', '活动时间'))
            self.assertIn('十一時三十分至下午一時', item['evidence'])
            self.assertEqual(extracted_time(item).hour, 11)

    def test_date_only_ocr_is_never_the_title_and_better_reading_wins(self):
        damaged = ': 28/11/2026 (Z 14%)'
        self.assertEqual(select_ocr_text([damaged, self.CAMPUS_NOTICE]), self.CAMPUS_NOTICE)
        item = local_extract(damaged)['items'][0]
        self.assertEqual((item['title'], item['date'], item['time']), ('Task to review', '2026-11-28', ''))
        self.assertEqual(select_ocr_text(['Submit your report at 18:00.', '示…']), 'Submit your report at 18:00.')

    def test_slash_date_disambiguation_and_incomplete_range(self):
        self.assertEqual(exact_date('11/28/2026'), '2026-11-28')
        self.assertEqual(exact_date('03/04/2026'), '')
        self.assertEqual(exact_date('03/04/2026 (星期五)'), '2026-04-03')
        self.assertEqual(exact_date('28/11/2026（星期五）'), '')
        change = self.CAMPUS_NOTICE.replace('下午一時', '另行通知')
        self.assertEqual(smart_extract(change)[0]['time'], '')


if __name__ == "__main__":
    unittest.main()
