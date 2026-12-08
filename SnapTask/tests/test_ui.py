import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import tempfile
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt, QDate, QDateTime, QMimeData, QTime, QUrl
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QMessageBox
from ui import MainWindow, ImportDialog, TaskDialog, Settings, HelpDot, apply_appearance, configure_display, clipboard_image, png_bytes, qdt
from core import Store, now, parse_stamp, stamp


class DesktopFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_display()
        cls.app = QApplication.instance() or QApplication([])
        apply_appearance(cls.app)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.window = MainWindow(self.store)
        self.window.timer.stop()
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()

    def tearDown(self):
        self.window.quitting = True
        self.app.removeEventFilter(self.window)
        for child in self.window.findChildren(TaskDialog):
            child.dirty = False
            child.reject()
        for card in list(self.window.cards):
            card.close()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.store.db.close()
        self.temp.cleanup()
        self.app.clipboard().clear()

    def image(self):
        image = QImage(1300, 720, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        return image

    def finish_worker(self, dialog):
        for _ in range(150):
            QTest.qWait(10)
            if dialog.results and not dialog.busy():
                break
        self.assertTrue(dialog.results)
        dialog.worker.wait(1000)

    def test_create_edit_complete_and_export(self):
        self.store.save_settings({'mode': 'advanced'})
        self.window.apply_preferences()
        d = TaskDialog(self.window)
        d.title.setText("Bring laptop")
        d.has_due.setChecked(True)
        d.due.setDateTime(qdt(now() + timedelta(days=2)))
        d.remind.setCurrentIndex(3)
        d.notes.setPlainText("Check charger")
        d.save_btn.click()
        task = self.store.get(d.saved_id)
        self.assertEqual(len(self.store.tasks()), 1)
        self.assertEqual(self.window.list.count(), 1)
        self.assertEqual(round((__import__('core').parse_stamp(task['due_at']) - __import__('core').parse_stamp(task['reminder_at'])).total_seconds()), 3600)
        e = TaskDialog(self.window, task=task)
        e.notes.setPlainText("Only the laptop")
        e.save()
        self.assertIn("Only the laptop", self.store.export_text())
        row = self.window.list.itemWidget(self.window.list.item(0))
        row.findChild(QCheckBox).click()
        self.app.processEvents()
        self.assertTrue(self.store.get(task['id'])['done'])
        self.assertEqual(self.window.list.count(), 1)
        row = self.window.list.itemWidget(self.window.list.item(0))
        self.assertTrue(row.findChild(QLabel, 'completedTitle').font().strikeOut())
        self.assertTrue(self.window.undo_btn.isVisible())
        self.window.undo_btn.click()
        self.assertFalse(self.store.get(task['id'])['done'])
        self.window.toggle_done(task['id'], True)
        self.window.view_buttons[1].click()
        self.assertEqual(self.window.list.count(), 1)

    def test_paste_pixels_keeps_resolution(self):
        image = self.image()
        self.app.clipboard().setImage(image)
        d = ImportDialog(self.window)
        d.paste_image()
        self.assertEqual(d.image.size(), image.size())
        self.assertFalse(d.use_btn.isEnabled())
        self.assertEqual(QImage.fromData(png_bytes(d.image)).size(), image.size())
        d.reject()

    def test_ctrl_v_from_main_routes_image(self):
        self.app.clipboard().setImage(self.image())
        with patch.object(self.window, "import_image") as receive:
            QTest.keyClick(self.window, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
            self.app.processEvents()
            self.assertEqual(receive.call_count, 1)
            self.assertEqual(receive.call_args.args[0].size(), self.image().size())

    def test_copied_file_and_choose_file(self):
        path = str(Path(self.temp.name) / "sample.png")
        self.image().save(path)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(path)])
        self.app.clipboard().setMimeData(mime)
        self.assertEqual(clipboard_image().size(), self.image().size())
        d = ImportDialog(self.window)
        with patch("ui.QFileDialog.getOpenFileName", return_value=(path, "Images")):
            d.choose_image()
        self.assertEqual(d.image.size(), self.image().size())
        d.reject()

    def test_ctrl_v_in_import_replaces_previous_image(self):
        d = ImportDialog(self.window, self.image())
        self.window.import_dialog = d
        d.show(); d.activateWindow(); self.app.processEvents()
        image = QImage(300, 200, QImage.Format.Format_RGB32); image.fill(Qt.GlobalColor.blue)
        self.app.clipboard().setImage(image)
        QTest.keyClick(d.text, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.app.processEvents()
        self.assertEqual(d.image.size(), image.size())
        self.window.import_dialog = None
        d.reject()

    def test_plain_text_paste_is_not_intercepted(self):
        self.store.save_settings({"mode":"advanced"})
        d = ImportDialog(self.window)
        self.window.import_dialog = d
        d.show(); d.activateWindow(); d.text.setFocus(); self.app.processEvents()
        self.app.clipboard().setText("Registration: November 20, 2026 18:00 HKT")
        QTest.keyClick(d.text, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertIn("Registration:", d.text.toPlainText())
        self.assertIsNone(d.image)
        self.window.import_dialog = None
        d.reject()

    def test_ocr_tempfile_cleanup_and_review(self):
        d = ImportDialog(self.window, self.image())
        paths = []
        def read_ocr(path):
            paths.append(path)
            self.assertTrue(Path(path).exists())
            return "Python workshop\nRegistration deadline: November 20, 2026 18:00 HKT"
        with patch("ui.windows_ocr", side_effect=read_ocr):
            d.extract()
            self.finish_worker(d)
        self.assertFalse(Path(paths[0]).exists())
        self.assertIn("Check the date", d.status.text())
        d.use()
        t = TaskDialog(self.window, extracted=d.selected)
        self.assertFalse(t.has_due.isChecked())
        self.assertEqual(len(self.store.tasks()), 0)
        t.save()
        self.assertIsNone(self.store.get(t.saved_id)['reminder_at'])

    def test_input_changes_clear_previous_results(self):
        d = ImportDialog(self.window)
        d.text.setPlainText("Workshop\nRegistration deadline: 2026-11-20 18:00 HKT")
        d.extract(); self.finish_worker(d)
        self.assertTrue(d.use_btn.isEnabled())
        d.set_image(self.image())
        self.assertFalse(d.use_btn.isEnabled())
        self.assertEqual(d.results, [])
        d.reject()

    def test_smart_results_stay_available_until_reviewed(self):
        d = ImportDialog(self.window, self.image())
        notice = ('The slides will be released on Friday. '
                  'Submit your project outline by December 15, 2026 at 18:00 HKT. '
                  'Attend the group discussion on December 17, 2026 at 14:30 HKT in Library 302.')
        with patch('ui.windows_ocr', return_value=notice):
            d.smart_btn.click()
            self.finish_worker(d)
        self.assertEqual(d.pick.count(), 2)
        self.assertTrue(d.is_smart)
        first, second = d.results
        self.assertEqual(len(self.store.tasks()), 0)
        d.pick.setCurrentIndex(1)
        self.assertIn(second['evidence'], d.review.toPlainText())
        self.assertIn('Library 302', d.review.toPlainText())
        with patch.object(TaskDialog, 'exec', return_value=0):
            d.use()
        self.assertEqual(d.pick.count(), 2)
        def save_review(editor):
            self.assertFalse(editor.has_due.isChecked())
            editor.save()
            return editor.result()
        with patch.object(TaskDialog, 'exec', save_review):
            d.use()
        self.assertEqual(d.pick.count(), 1)
        self.assertEqual(len(self.store.tasks()), 1)
        self.assertIsNone(self.store.tasks()[0]['reminder_at'])
        d.use()
        self.assertEqual(d.selected, first)

    def test_reminder_snooze_and_no_duplicate(self):
        tid = self.store.save_task({"title":"Reminder", "due_at":stamp(now()+timedelta(hours=1)), "reminder_at":stamp(now()-timedelta(minutes=1))})
        self.window.check_reminders()
        self.assertEqual(len(self.window.cards), 1)
        self.window.check_reminders()
        self.assertEqual(len(self.window.cards), 1)
        self.window.cards[0].snooze(10)
        self.assertIsNone(self.store.get(tid)['delivered_at'])
        self.assertEqual(self.store.due_reminders(), [])

    def test_english_ui_font_size_and_minimal_editor(self):
        self.assertEqual(self.app.font().pointSize(), 12)
        self.assertIn("Paste image", self.window.paste_btn.text())
        d = TaskDialog(self.window)
        d.show(); self.app.processEvents()
        self.assertFalse(d.details.isVisible())
        self.assertFalse(d.when_panel.isVisible())
        self.assertTrue(d.save_btn.isVisible())
        self.assertGreaterEqual(d.width(), 385)
        d.dirty = False; d.reject()
        s = Settings(self.window)
        self.assertEqual([s.font_size.itemData(i) for i in range(3)], ['small','medium','large'])
        self.assertEqual(s.font_size.currentData(), 'medium')
        self.assertTrue(s.advanced_panel.isHidden())
        s.reject()

    def test_welcome_and_mode_switch_keep_existing_reminders(self):
        self.window.show_welcome(); self.app.processEvents()
        welcome = self.window.welcome
        self.assertEqual(welcome.modes.value(), 'simple')
        self.assertTrue(all(dot.toolTip() for dot in welcome.findChildren(HelpDot)))
        welcome.modes.advanced.click()
        welcome.accept()
        self.app.processEvents()
        self.assertEqual(self.store.settings()['mode'], 'advanced')
        when = now().replace(microsecond=0) + timedelta(days=5)
        tid = self.store.save_task({'title': 'A meeting', 'due_at': stamp(when), 'reminder_at': stamp(when-timedelta(hours=3)), 'notes': 'Keep this'})
        settings = Settings(self.window)
        settings.show(); self.app.processEvents()
        self.assertTrue(settings.advanced_panel.isVisible())
        settings.modes.simple.click()
        settings.font_size.setCurrentIndex(settings.font_size.findData('large'))
        self.assertTrue(settings.advanced_panel.isHidden())
        settings.save()
        self.assertEqual(self.app.font().pointSize(), 14)
        self.assertFalse(self.window.advanced)
        editor = TaskDialog(self.window, task=self.store.get(tid))
        editor.show(); self.app.processEvents()
        self.assertFalse(editor.time_hint.isVisible())
        self.assertFalse(editor.more.isVisible())
        self.assertEqual(editor.remind.currentData(), 'existing')
        editor.title.setText('A renamed meeting'); editor.save()
        self.assertEqual(self.store.get(tid)['reminder_at'], stamp(when-timedelta(hours=3)))
        self.assertEqual(self.store.get(tid)['notes'], 'Keep this')

    def test_calendar_presets_reopen_and_follow_new_deadline(self):
        self.store.save_settings({'mode': 'simple'})
        editor = TaskDialog(self.window)
        editor.title.setText('Month end')
        editor.has_due.setChecked(True)
        editor.due.setDateTime(QDateTime(QDate(2032, 3, 31), QTime(14, 30)))
        for choice, expected in {'1d': (2032,3,30), '2d': (2032,3,29), '3d': (2032,3,28),
                '1w': (2032,3,24), '2w': (2032,3,17), '3w': (2032,3,10),
                '1m': (2032,2,29), '2m': (2032,1,31), '3m': (2031,12,31)}.items():
            index = editor.remind.findData(choice)
            self.assertGreaterEqual(index, 0)
            editor.remind.setCurrentIndex(index)
            actual = parse_stamp(editor.value()['reminder_at']).astimezone()
            self.assertEqual((actual.year, actual.month, actual.day, actual.hour, actual.minute), (*expected, 14, 30))
        editor.remind.setCurrentIndex(editor.remind.findData('1m'))
        editor.save()
        ident = editor.saved_id
        reopened = TaskDialog(self.window, task=self.store.get(ident))
        self.assertEqual(reopened.remind.currentData(), '1m')
        reopened.due.setDateTime(QDateTime(QDate(2032, 4, 30), QTime(9, 45)))
        reopened.save()
        self.assertEqual(parse_stamp(self.store.get(ident)['reminder_at']).astimezone().strftime('%Y-%m-%d %H:%M'), '2032-03-30 09:45')
        self.store.snooze([ident], 10)
        self.assertIsNone(self.store.get(ident)['reminder_preset'])

    def test_ordinary_startup_options_and_independent_floating_panel(self):
        self.window.show_welcome()
        welcome = self.window.welcome
        welcome.start.show()  # exercise the Windows control without editing a real registry
        welcome.start.setChecked(True)
        welcome.card.setChecked(True)
        with patch('ui.set_startup') as startup:
            welcome.accept()
            startup.assert_called_once_with(True)
        self.assertEqual(self.store.settings()['mode'], 'simple')
        self.assertEqual(len(self.window.cards), 1)
        self.assertTrue(self.window.edge_btn.isVisible())
        panel = self.window.cards[0]
        self.window.edge_btn.click()
        self.assertEqual(self.window.cards, [panel])
        self.window.hide()
        self.app.processEvents()
        self.assertTrue(panel.isVisible())
        self.window.show()
        settings = Settings(self.window)
        settings.show()
        self.assertTrue(settings.start.isVisible())
        self.assertTrue(settings.card.isVisible())
        self.assertTrue(settings.card.isChecked())
        settings.start.setEnabled(True)
        settings.start.setChecked(False)
        settings.card.setChecked(False)
        settings.top.setChecked(True)
        with patch('ui.set_startup') as startup:
            settings.save()
            startup.assert_called_once_with(False)
        self.assertFalse(self.store.settings()['startup_card'])
        self.assertEqual(len(self.window.cards), 1)
        self.assertTrue(self.window.cards[0].windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

    def test_right_panel_includes_distant_and_undated_and_reacts_to_completion(self):
        meeting = self.store.save_task({'title': 'Meeting in two weeks', 'due_at': stamp(now()+timedelta(days=14))})
        self.store.save_task({'title': 'Undated idea'})
        self.window.refresh()
        def titles():
            self.app.processEvents()
            return [x.text() for x in self.window.next_panel.findChildren(QLabel) if x.isVisible()]
        self.assertIn('Meeting in two weeks', titles())
        self.assertIn('Undated idea', titles())
        self.assertIn('No time set', titles())
        self.window.toggle_done(meeting, True); self.app.processEvents()
        self.assertNotIn('Meeting in two weeks', titles())
        self.window.undo_complete()
        self.assertIn('Meeting in two weeks', titles())


if __name__ == "__main__":
    unittest.main()
