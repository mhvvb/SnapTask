import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import string
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from PySide6.QtGui import QImage
from PySide6.QtCore import Qt
from core import Store, display_time, now, stamp, local_extract
from i18n import CATALOG, LANGUAGES, language, set_language, tr
from ui import MainWindow, Settings, TaskDialog, ImportDialog, apply_appearance, configure_display, png_bytes


class Languages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configure_display()
        cls.app = QApplication.instance() or QApplication([])
        apply_appearance(cls.app)

    def setUp(self):
        set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.window = MainWindow(self.store)
        self.window.timer.stop()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.quitting = True
        self.app.removeEventFilter(self.window)
        for c in list(self.window.cards): c.close()
        self.window.close(); self.window.deleteLater()
        self.app.processEvents()
        self.store.db.close(); self.tmp.cleanup()
        set_language("en"); apply_appearance(self.app)

    def test_settings_switches_all_languages_live_and_keeps_tasks(self):
        # A task title equal to an interface label must remain user text.
        tid = self.store.save_task({"title": "Settings", "notes": "原文 / 原文 / 원문", "evidence": "Do not translate me"})
        for code in ("zh", "ja", "ko", "en", "ko", "zh", "en"):
            with self.subTest(code=code):
                s = Settings(self.window)
                s.show(); self.app.processEvents()
                self.assertEqual(s.language_box.count(), 4)
                s.language_box.setCurrentIndex(s.language_box.findData(code))
                s.save()
                self.app.processEvents()
                self.assertEqual(language(), code)
                self.assertEqual(self.store.settings()["language"], code)
                self.assertEqual(self.window.paste_btn.text(), tr("Paste image"))
                self.assertEqual(self.window.view_buttons[0].text(), tr("To do"))
                self.assertIn(tr("{count} to do · Saved on this computer", count=1), self.window.stats.text())
                row = self.window.list.itemWidget(self.window.list.item(0))
                self.assertIn("Settings", [w.text() for w in row.findChildren(QLabel)])
                self.assertEqual(self.store.get(tid)["notes"], "原文 / 原文 / 원문")
                d = TaskDialog(self.window, task=self.store.get(tid))
                d.show(); self.app.processEvents()
                self.assertEqual(d.title.text(), "Settings")
                self.assertEqual(d.save_btn.text(), tr("Save task"))
                self.assertEqual(d.windowTitle(), tr("Edit task"))
                self.assertEqual(d.due.locale().name(), {"en":"en_GB","zh":"zh_CN","ja":"ja_JP","ko":"ko_KR"}[code])
                d.dirty = False; d.reject(); d.deleteLater(); s.deleteLater()

    def test_language_is_loaded_on_next_launch(self):
        self.store.save_settings({"language": "ja"})
        reopened = Store(self.tmp.name)
        other = MainWindow(reopened)
        other.timer.stop()
        self.assertEqual(other.paste_btn.text(), "画像を貼り付け")
        self.assertEqual(language(), "ja")
        other.quitting = True
        self.app.removeEventFilter(other)
        other.close(); other.deleteLater(); self.app.processEvents()
        reopened.db.close()

    def test_popups_errors_export_and_dates_follow_language(self):
        tid = self.store.save_task({"title":"Keep my words", "due_at":stamp(now()+timedelta(hours=1)), "notes":"untouched"})
        for code in LANGUAGES:
            with self.subTest(code=code):
                self.window.change_language(code)
                card = self.window.show_card([tid])
                self.app.processEvents()
                buttons = [b.text() for b in card.findChildren(QPushButton)]
                self.assertIn(tr("In 10 min"), buttons)
                self.assertEqual(card.windowTitle(), tr("Time to act"))
                self.assertEqual(QCoreApplication.translate("QDialogButtonBox", "&Yes"), tr("Yes"))
                image = QImage(1300, 720, QImage.Format.Format_RGB32)
                image.fill(Qt.GlobalColor.white)
                self.assertEqual(QImage.fromData(png_bytes(image)).size(), image.size())
                self.assertIn("Keep my words", self.store.export_text())
                self.assertIn(tr("SnapTask · My tasks"), self.store.export_text())
                self.assertEqual(display_time(None), tr("No date yet"))
                with self.assertRaises(ValueError) as error: self.store.save_task({"title":""})
                self.assertEqual(str(error.exception), tr("Please enter a task title."))
                result = local_extract("Workshop\nRegistration: 2026-11-25 18:00")
                self.assertEqual(result["mode"], tr("Check the date before saving."))
                card.close()

    def test_every_translation_preserves_format_placeholders(self):
        formatter = string.Formatter()
        for source, entries in CATALOG.items():
            fields = {f for _,f,_,_ in formatter.parse(source) if f}
            for code, translated in entries.items():
                self.assertTrue(translated, (source, code))
                self.assertEqual(fields, {f for _,f,_,_ in formatter.parse(translated) if f}, (source, code))
        self.assertEqual(set_language("invalid-language"), "en")


if __name__ == "__main__": unittest.main()
