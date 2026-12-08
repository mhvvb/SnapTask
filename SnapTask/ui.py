"""Small English desktop interface, native high-DPI text and clipboard images."""
from __future__ import annotations
import argparse
import ctypes
import hashlib
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PySide6.QtCore import Qt, QBuffer, QByteArray, QDateTime, QEvent, QIODevice, QLocale, QLockFile, QPoint, QSize, QThread, QTimer, Signal, QTranslator, QObject
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QPainter, QPixmap, QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QRadioButton, QSizePolicy, QStackedWidget, QSystemTrayIcon, QTextEdit, QToolTip, QVBoxLayout, QWidget
from appearance import stylesheet
from core import APP_VERSION, FONT_SIZES, KINDS, Store, display_time, extracted_time, local_extract, now, parse_stamp, set_startup, stamp, startup_enabled, windows_ocr
from smart_extract import smart_extract
from i18n import LANGUAGES, language, set_language, source_text, tr
KIND_NAMES = dict(zip(KINDS, ['Registration deadline', 'Submission deadline', 'Event time', 'Other']))

def configure_display():
    if sys.platform == 'win32':
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
    if QApplication.instance() is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedKingdom))

def apply_appearance(app, font_size=12):
    app.setStyle('Fusion')
    families = {'en': 'Segoe UI', 'zh': 'Microsoft YaHei UI', 'ja': 'Yu Gothic UI', 'ko': 'Malgun Gothic'} if sys.platform == 'win32' else {'en': 'DejaVu Sans', 'zh': 'Noto Sans CJK SC', 'ja': 'Noto Sans CJK JP', 'ko': 'Noto Sans CJK KR'}
    f = QFont(families[language()])
    f.setPointSize(max(10, min(int(font_size), 16)))
    app.setFont(f)
    app.setStyleSheet(stylesheet(f.pointSize()))

def label(text, name=None, user_text=False):
    w = QLabel(text if user_text else tr(text))
    w._snap_user_text = user_text
    if not user_text:
        w._snap_source_text = text
        w._snap_last_text = w.text()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(True)
    if name:
        w.setObjectName(name)
    return w

def button(text, callback=None, primary=False):
    b = QPushButton(tr(text))
    b._snap_source_text, b._snap_last_text = (text, b.text())
    if primary:
        b.setObjectName('primary')
    if callback:
        b.clicked.connect(callback)
    return b

def icon():
    result = QIcon()
    for size in (32, 64, 128, 256):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#118674'))
        p.drawRoundedRect(0, 0, size, size, size / 4, size / 4)
        f = QFont('Segoe UI', weight=QFont.Weight.Bold)
        f.setPixelSize(int(size * 0.63))
        p.setFont(f)
        p.setPen(QColor('white'))
        p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, 'S')
        p.end()
        result.addPixmap(pix)
    return result

def qdt(dt):
    return QDateTime.fromMSecsSinceEpoch(int(dt.timestamp() * 1000)).toLocalTime()

def local_zone():
    z = now().strftime('%z')
    return tr('Local time · UTC{offset}', offset=z[:3] + ':' + z[3:])

def current_locale():
    return QLocale({'en': 'en_GB', 'zh': 'zh_CN', 'ja': 'ja_JP', 'ko': 'ko_KR'}[language()])

class StandardButtons(QTranslator):

    def isEmpty(self):
        return False

    def translate(self, context, source, disambiguation=None, n=-1):
        bare = source.replace('&', '')
        # None means "no translation" (a null QString). An empty string would
        # replace unrelated Qt internal text and can break image allocation checks.
        return tr(bare) if bare in ('Yes', 'No', 'OK', 'Cancel', 'Save', 'Open', 'Close') else None

def translate_tree(root):
    """Retain source labels so repeated live switches never translate user data."""
    locale = current_locale()
    objects = [root] + root.findChildren(QObject)
    for obj in objects:
        if isinstance(obj, QWidget):
            obj.setLocale(locale)
        for prop, get, put in [('title', 'windowTitle', 'setWindowTitle'), ('placeholder', 'placeholderText', 'setPlaceholderText'), ('tooltip', 'toolTip', 'setToolTip')]:
            if not hasattr(obj, get):
                continue
            value = getattr(obj, get)()
            source = getattr(obj, '_snap_source_' + prop, None)
            if source is None or value != getattr(obj, '_snap_last_' + prop, None):
                source = source_text(value)
            setattr(obj, '_snap_source_' + prop, source)
            translated = tr(source)
            getattr(obj, put)(translated)
            setattr(obj, '_snap_last_' + prop, translated)
        if isinstance(obj, (QLabel, QPushButton, QCheckBox, QRadioButton, QAction)) and (not getattr(obj, '_snap_user_text', False)):
            value = obj.text()
            source = getattr(obj, '_snap_source_text', None)
            if source is None or value != getattr(obj, '_snap_last_text', None):
                source = source_text(value)
            obj._snap_source_text = source
            obj.setText(tr(source))
            obj._snap_last_text = obj.text()
        if isinstance(obj, QComboBox):
            previous = getattr(obj, '_snap_combo_items', [])
            sources = [source_text(obj.itemText(i)) for i in range(obj.count())] if len(previous) != obj.count() else previous
            obj._snap_combo_items = sources
            for i, source in enumerate(sources):
                obj.setItemText(i, tr(source))
        if isinstance(obj, QDateTimeEdit):
            obj.setDisplayFormat('dd MMM yyyy, HH:mm' if language() == 'en' else 'yyyy-MM-dd HH:mm')

def clipboard_image():
    clip = QApplication.clipboard()
    mime = clip.mimeData()
    if mime and mime.hasImage():
        image = clip.image()
        if not image.isNull():
            return image
    if mime and mime.hasUrls():
        for url in mime.urls():
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in ('.png', '.jpg', '.jpeg'):
                image = QImage(url.toLocalFile())
                if not image.isNull():
                    return image
    return None

def png_bytes(image):
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buf, 'PNG'):
        raise ValueError(tr('Could not read the image. Try copying it again.'))
    return bytes(data)

class Worker(QThread):
    result = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.result.emit(self.fn())
        except Exception as exc:
            self.failed.emit(str(exc) if isinstance(exc, ValueError) else tr('Could not read the screenshot. Try a clearer image or enter the task yourself.'))

class ImportDialog(QDialog):

    def __init__(self, main, image=None):
        super().__init__(main)
        self.main, self.selected, self.worker = (main, None, None)
        self.is_smart = False
        self.image, self.results = (None, [])
        self.setWindowTitle(tr('Add from screenshot'))
        self.advanced = main.advanced
        self.resize(760 if self.advanced else 680, 515)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.addWidget(label('Screenshot → task', 'subtitle'))
        tools = QHBoxLayout()
        self.paste_btn = button('Paste image  Ctrl+V', self.paste_image)
        self.choose_btn = button('Choose image…', self.choose_image)
        tools.addWidget(self.paste_btn)
        tools.addWidget(self.choose_btn)
        tools.addStretch()
        self.run_btn = button('Read input' if self.advanced else 'Read screenshot', self.extract, True)
        tools.addWidget(self.run_btn)
        layout.addLayout(tools)
        columns = QHBoxLayout()
        left, right = (QVBoxLayout(), QVBoxLayout())
        self.preview = label('Copy a screenshot, then press Ctrl+V.\nOr choose a PNG / JPG file.', 'muted')
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(280, 200)
        self.preview.setMaximumHeight(270)
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        left.addWidget(self.preview, 1)
        self.text = QTextEdit()
        self.text.setPlaceholderText(tr('Or paste notice text here…'))
        self.text.textChanged.connect(self.invalidate_results)
        self.text.setMaximumHeight(170)
        left.addWidget(self.text)
        self.text.setVisible(self.advanced)
        self.clear_btn = button('Clear input', self.clear_input)
        self.clear_btn.setObjectName('link')
        left.addWidget(self.clear_btn)
        self.clear_btn.setVisible(self.advanced)
        right.addWidget(label('Review the result', 'tag'))
        self.pick = QComboBox()
        self.pick.currentIndexChanged.connect(self.show_result)
        right.addWidget(self.pick)
        self.review = QTextEdit()
        self.review.setReadOnly(True)
        self.review.setPlaceholderText(tr('Extracted tasks appear here.\nCheck the date before saving.'))
        right.addWidget(self.review, 1)
        columns.addLayout(left, 1)
        columns.addSpacing(12)
        columns.addLayout(right, 1)
        layout.addLayout(columns, 1)
        self.status = label('SnapTask reads the screenshot on your computer.', 'muted')
        recognition = QHBoxLayout()
        recognition.addWidget(self.status, 1)
        self.smart_btn = button('Smart extract', self.extract_smart)
        recognition.addWidget(self.smart_btn)
        layout.addLayout(recognition)
        footer = QHBoxLayout()
        footer.addWidget(button('Enter manually', self.manual))
        footer.addWidget(button('Cancel', self.reject))
        footer.addStretch()
        self.use_btn = button('Review task', self.use, True)
        self.use_btn.setEnabled(False)
        footer.addWidget(self.use_btn)
        layout.addLayout(footer)
        if image is not None:
            self.set_image(image)

    def busy(self):
        return self.worker is not None and self.worker.isRunning()

    def invalidate_results(self):
        self.is_smart = False
        self.results = []
        self.pick.clear()
        self.review.clear()
        self.use_btn.setEnabled(False)
        self.status.setText(tr('Input changed. Read it again when ready.'))

    def clear_input(self):
        if not self.busy():
            self.image = None
            self.preview.clear()
            self.preview.setText(tr('Paste a screenshot or choose an image.'))
            self.text.clear()
            self.invalidate_results()

    def set_image(self, image):
        if self.busy():
            return False
        if image.isNull() or image.width() * image.height() > 25000000:
            QMessageBox.warning(self, tr('Image not supported'), tr('Use a valid image smaller than 25 megapixels.'))
            return False
        self.image = image.copy()
        self.text.clear()
        self.invalidate_results()
        self.update_preview()
        self.status.setText(tr('Screenshot ready. Click Read screenshot.'))
        return True

    def update_preview(self):
        if self.image is None:
            return
        ratio = self.devicePixelRatioF()
        size = self.preview.size() - QSize(16, 16)
        pix = QPixmap.fromImage(self.image).scaled(max(1, int(size.width() * ratio)), max(1, int(size.height() * ratio)), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(ratio)
        self.preview.setPixmap(pix)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'preview'):
            self.update_preview()

    def paste_image(self):
        image = clipboard_image()
        if image is None:
            QMessageBox.information(self, tr('No image to paste'), tr('Copy an image or take a screenshot with Win+Shift+S, then paste it here.'))
        else:
            self.set_image(image)

    def choose_image(self):
        if self.busy():
            return
        path, _ = QFileDialog.getOpenFileName(self, tr('Choose a screenshot'), '', tr('Images (*.png *.jpg *.jpeg)'))
        if path:
            try:
                if Path(path).stat().st_size > 10 * 1024 * 1024:
                    raise ValueError(tr('Use an image file smaller than 10 MB.'))
                self.set_image(QImage(path))
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, tr('Could not open image'), str(exc))

    def extract_smart(self):
        self.extract(smart=True)

    def extract(self, _checked=False, *, smart=False):
        if self.busy():
            return
        text = self.text.toPlainText().strip()
        if self.image is None and (not text):
            QMessageBox.information(self, tr('Add an input first'), tr('Paste an image, choose an image file, or paste notice text.'))
            return
        image = self.image.copy() if self.image is not None else None
        self.results = []
        self.refresh_suggestions()
        self.review.clear()

        def work():
            raw = text
            if not raw and image is not None:
                with tempfile.TemporaryDirectory(prefix='snaptask-ocr-') as folder:
                    path = str(Path(folder) / 'screenshot.png')
                    ocr_image = image
                    if max(image.width(), image.height()) > 2500:
                        ocr_image = image.scaled(2500, 2500, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    if not ocr_image.save(path, 'PNG'):
                        raise ValueError(tr('Could not prepare the screenshot for reading.'))
                    raw = windows_ocr(path)
            if smart:
                try:
                    result = {'items': smart_extract(raw), 'smart': True,
                              'mode': tr('Smart suggestions · check each task before saving.')}
                except (ImportError, OSError, RuntimeError, ValueError):
                    result = local_extract(raw)
                    result['mode'] = tr('Local AI could not read this notice. Showing basic extraction instead.')
            else:
                result = local_extract(raw)
            result['recognized_text'] = raw
            return result
        for w in (self.run_btn, self.smart_btn, self.use_btn, self.paste_btn, self.choose_btn, self.clear_btn):
            w.setEnabled(False)
        self.text.setReadOnly(True)
        self.status.setText(tr('Finding tasks on your computer…' if smart else 'Reading your notice…'))
        self.worker = Worker(work)
        self.worker.result.connect(self.received)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.finished_work)
        self.worker.start()

    def finished_work(self):
        for w in (self.run_btn, self.smart_btn, self.paste_btn, self.choose_btn, self.clear_btn):
            w.setEnabled(True)
        self.text.setReadOnly(False)
        self.use_btn.setEnabled(bool(self.results))

    def received(self, result):
        self.results = result['items']
        self.is_smart = bool(result.get('smart'))
        self.refresh_suggestions()
        if result.get('recognized_text'):
            self.text.blockSignals(True)
            self.text.setPlainText(result['recognized_text'])
            self.text.blockSignals(False)
        self.status.setText(result['mode'] if self.results else tr(
            'No personal action found. You can still enter a task manually.' if self.is_smart else 'No task found. Try a clearer notice.'))
        self.show_result()

    def refresh_suggestions(self):
        self.pick.blockSignals(True)
        self.pick.clear()
        for i, t in enumerate(self.results, 1):
            name = t['title'][:42]
            if self.is_smart:
                self.pick.addItem(f'{i}/{len(self.results)} · {name}')
            else:
                self.pick.addItem(name + ' · ' + (t['date'] or tr('Date to confirm')))
        self.pick.blockSignals(False)
        self.use_btn.setEnabled(bool(self.results) and not self.busy())

    def failed(self, message):
        self.status.setText(message)

    def show_result(self, *_):
        if not 0 <= self.pick.currentIndex() < len(self.results):
            return
        t = self.results[self.pick.currentIndex()]
        clock = t['time'] or tr('Confirm time')
        if t.get('end_time'):
            clock += '–' + t['end_time']
        result = t['title'] + '\n\n' + tr('Date') + ': ' + (t['date'] or tr('Confirm date')) + '\n' + tr('Time') + ': ' + clock
        if t['location']:
            result += '\n' + tr('Location') + ': ' + t['location']
        if self.advanced:
            result += '\n' + tr('Source time zone') + ': ' + (t['timezone'] or tr('Not specified'))
        if self.advanced or self.is_smart or t.get('end_time') or t['location']:
            result += '\n\n' + tr('Source') + '\n' + t['evidence']
        else:
            result += '\n\n' + tr('Check the date and time against the source.')
        self.review.setPlainText(result)

    def manual(self):
        if not self.busy():
            self.selected = None
            self.accept()

    def use(self):
        index = self.pick.currentIndex()
        if 0 <= index < len(self.results):
            if self.busy():
                self.worker.wait(1000)
            if self.is_smart and len(self.results) > 1:
                editor = TaskDialog(self.main, extracted=self.results[index])
                if editor.exec() == QDialog.DialogCode.Accepted:
                    self.results.pop(index)
                    self.refresh_suggestions()
                    self.show_result()
                editor.deleteLater()
                return
            self.selected = self.results[index]
            self.accept()

    def reject(self):
        if self.busy():
            QMessageBox.information(self, tr('Still reading'), tr('Please wait for recognition to finish.'))
        else:
            super().reject()

    def closeEvent(self, event):
        event.ignore() if self.busy() else event.accept()

class TaskDialog(QDialog):

    def __init__(self, main, task=None, extracted=None):
        super().__init__(main)
        self.main, self.task = (main, dict(task or {}))
        self.saved_id, self.dirty = (None, False)
        self.setWindowTitle(tr('Edit task') if task else tr('New task'))
        self.resize(530 if main.advanced else 460, 330)
        self.setMinimumWidth(475 if main.advanced else 385)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.addWidget(label('What needs doing?', 'subtitle'))
        self.title = QLineEdit(self.task.get('title', ''))
        self.title.setPlaceholderText(tr('Task name'))
        layout.addWidget(self.title)
        self.has_due = QCheckBox(tr('Add a date && time'))
        self.has_due.setChecked(bool(self.task.get('due_at')))
        layout.addWidget(self.has_due)
        self.when_panel = QWidget()
        form = QFormLayout(self.when_panel)
        form.setContentsMargins(0, 0, 0, 0)
        self.due = QDateTimeEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat('dd MMM yyyy, HH:mm')
        self.due.setDateTime(qdt(parse_stamp(self.task['due_at']) if self.task.get('due_at') else now().replace(second=0, microsecond=0) + timedelta(days=1)))
        form.addRow(tr('When'), self.due)
        self.remind = QComboBox()
        self.remind.setMaxVisibleItems(14)
        reminder_choices = [('No reminder', None), ('At this time', 0)]
        if main.advanced:
            reminder_choices += [('10 minutes before', 10), ('1 hour before', 60)]
        for unit, singular, plural in [('d', '1 day before', '{n} days before'),
                                       ('w', '1 week before', '{n} weeks before'),
                                       ('m', '1 month before', '{n} months before')]:
            reminder_choices.append((singular, f'1{unit}'))
            for n in (2, 3):
                reminder_choices.append((plural, f'{n}{unit}'))
        if main.advanced:
            reminder_choices.append(('Custom time…', 'custom'))
        for name, data in reminder_choices:
            self.remind.addItem(tr(name, n=data[0]) if '{n}' in name else tr(name), data)
        self.custom = QDateTimeEdit()
        self.custom.setCalendarPopup(True)
        self.custom.setDisplayFormat('dd MMM yyyy, HH:mm')
        self.custom.setDateTime(qdt(parse_stamp(self.task['reminder_at']) if self.task.get('reminder_at') else now() + timedelta(hours=1)))
        if self.task.get('reminder_at'):
            preset = self.task.get('reminder_preset')
            if isinstance(preset, str) and preset.isdecimal():
                preset = int(preset)
            current = preset if preset is not None and self.remind.findData(preset) >= 0 else (
                0 if self.task['reminder_at'] == self.task.get('due_at') else 'custom')
            if not main.advanced and current == 'custom':
                self.remind.addItem(tr('Keep existing reminder'), 'existing')
                current = 'existing'
            self.remind.setCurrentIndex(self.remind.findData(current))
        elif not task:
            self.remind.setCurrentIndex(self.remind.findData(0))
        form.addRow(tr('Remind me'), self.remind)
        form.addRow(self.custom)
        self.reminder_preview = label('', 'muted', user_text=True)
        form.addRow(self.reminder_preview)
        layout.addWidget(self.when_panel)
        self.time_hint = label(local_zone(), 'muted')
        layout.addWidget(self.time_hint)
        self.more = QCheckBox(tr('More details'))
        layout.addWidget(self.more)
        self.more.setVisible(main.advanced)
        self.details = QWidget()
        detail = QFormLayout(self.details)
        detail.setContentsMargins(0, 0, 0, 0)
        self.kind = QComboBox()
        for code in KINDS:
            self.kind.addItem(KIND_NAMES[code], code)
        idx = self.kind.findData(self.task.get('kind', KINDS[-1]))
        self.kind.setCurrentIndex(max(0, idx))
        self.location = QLineEdit(self.task.get('location', ''))
        self.simple_location = bool(not main.advanced and (self.task.get('location') or (
            extracted and extracted.get('location'))))
        self.notes = QTextEdit(self.task.get('notes', ''))
        self.notes.setPlaceholderText(tr('Notes or a short checklist'))
        self.notes.setMaximumHeight(100)
        self.source = QTextEdit(self.task.get('evidence', ''))
        self.source.setReadOnly(True)
        self.source.setMaximumHeight(75)
        detail.addRow(tr('Type'), self.kind)
        if self.simple_location:
            location_row = QFormLayout()
            location_row.addRow(tr('Location'), self.location)
            layout.insertLayout(2, location_row)
        else:
            detail.addRow(tr('Location'), self.location)
        detail.addRow(tr('Notes'), self.notes)
        if self.task.get('evidence') or extracted:
            detail.addRow(tr('Source'), self.source)
        layout.addWidget(self.details)
        self.hint = label('No date? You can still save this task.', 'muted')
        layout.addWidget(self.hint)
        layout.addStretch()
        footer = QHBoxLayout()
        if task:
            delete = button('Delete', self.delete)
            delete.setObjectName('danger')
            footer.addWidget(delete)
        footer.addStretch()
        footer.addWidget(button('Cancel', self.reject))
        self.save_btn = button('Save task', self.save, True)
        footer.addWidget(self.save_btn)
        layout.addLayout(footer)
        self.has_due.toggled.connect(self.update_visibility)
        self.remind.currentIndexChanged.connect(self.update_visibility)
        self.due.dateTimeChanged.connect(self.update_reminder_preview)
        self.custom.dateTimeChanged.connect(self.update_reminder_preview)
        self.more.toggled.connect(self.update_visibility)
        for obj, signal in [(self.title, 'textChanged'), (self.has_due, 'toggled'), (self.due, 'dateTimeChanged'), (self.remind, 'currentIndexChanged'), (self.custom, 'dateTimeChanged'), (self.location, 'textChanged'), (self.notes, 'textChanged'), (self.kind, 'currentIndexChanged')]:
            getattr(obj, signal).connect(self.changed)
        if extracted:
            self.fill_extracted(extracted)
        self.update_visibility()
        self.dirty = False

    def changed(self, *_):
        self.dirty = True

    def update_visibility(self, *_):
        self.when_panel.setVisible(self.has_due.isChecked())
        self.hint.setVisible(not self.has_due.isChecked())
        self.custom.setVisible(self.main.advanced and self.remind.currentData() == 'custom')
        self.details.setVisible(self.main.advanced and self.more.isChecked())
        self.time_hint.setVisible(self.main.advanced and (self.has_due.isChecked() or bool(self.time_hint.property('hasSourceZone'))))
        self.update_reminder_preview()
        self.adjustSize()

    def reminder_value(self):
        """Return the reminder instant and the re-usable choice, if relative."""
        timing = self.remind.currentData()
        if not self.has_due.isChecked() or timing is None:
            return None, None
        if timing == 'existing':
            return self.task.get('reminder_at'), self.task.get('reminder_preset')
        if timing == 'custom':
            return self.datetime_stamp(self.custom.dateTime()), None
        due = self.due.dateTime()
        if isinstance(timing, int):
            return self.datetime_stamp(due.addSecs(-timing * 60)), str(timing)
        amount, unit = int(timing[:-1]), timing[-1]
        when = due.addMonths(-amount) if unit == 'm' else due.addDays(-amount * (7 if unit == 'w' else 1))
        return self.datetime_stamp(when), timing

    @staticmethod
    def datetime_stamp(value):
        return stamp(datetime.fromtimestamp(value.toMSecsSinceEpoch() / 1000, timezone.utc))

    def update_reminder_preview(self, *_):
        when, _ = self.reminder_value()
        self.reminder_preview.setVisible(bool(when))
        if when:
            self.reminder_preview.setText(tr('Reminder: {time}', time=display_time(when)))

    def fill_extracted(self, t):
        self.title.setText(t['title'])
        self.kind.setCurrentIndex(max(0, self.kind.findData(t['kind'])))
        self.location.setText(t['location'])
        summary = [tr('Time') + ': ' + t['time'] + '–' + t['end_time']] if t.get('end_time') else []
        self.notes.setPlainText('\n'.join(summary + ['□ ' + a for a in t['actions']] + t['uncertainties']))
        self.source.setPlainText(t['evidence'])
        self.hint.setText(tr('Check the time before setting a reminder.'))
        self.has_due.setChecked(False)
        dt = extracted_time(t)
        if dt is not None:
            self.has_due.setText(tr('Use this date and time'))
            self.due.setDateTime(qdt(dt))
            self.remind.setCurrentIndex(self.remind.findData(0))
            self.hint.setText(tr('Suggested: {time}. Tick the box after checking it.', time=display_time(stamp(dt))))
        if self.main.advanced and t['timezone']:
            self.time_hint.setProperty('hasSourceZone', True)
            self.time_hint.setText(local_zone() + '  /  ' + tr('Source time zone: {zone}', zone=t['timezone']))
        self.more.setChecked(bool(t['uncertainties']))

    def value(self):
        t = dict(self.task)
        t.update(title=self.title.text().strip(), kind=self.kind.currentData(), location=self.location.text().strip(), notes=self.notes.toPlainText(), evidence=self.source.toPlainText(), due_at=None, reminder_at=None, reminder_preset=None)
        if self.has_due.isChecked():
            t['due_at'] = self.datetime_stamp(self.due.dateTime())
            t['reminder_at'], t['reminder_preset'] = self.reminder_value()
        latest = self.main.store.get(t['id']) if t.get('id') else None
        t['done'] = latest['done'] if latest else False
        return t

    def save(self):
        t = self.value()
        old = self.main.store.get(t['id']) if t.get('id') else None
        if t['reminder_at'] and parse_stamp(t['reminder_at']) <= now() and (not t['done']):
            if not old or old['reminder_at'] != t['reminder_at']:
                if QMessageBox.question(self, tr('Reminder time has passed'), tr('Show this reminder as soon as you save?')) != QMessageBox.StandardButton.Yes:
                    return
        try:
            self.saved_id = self.main.store.save_task(t)
        except ValueError as exc:
            QMessageBox.warning(self, tr('Cannot save yet'), str(exc))
            return
        self.main.refresh()
        self.dirty = False
        self.accept()
        QTimer.singleShot(150, self.main.check_reminders)

    def delete(self):
        if QMessageBox.question(self, tr('Delete task?'), tr('This task will be removed.')) == QMessageBox.StandardButton.Yes:
            self.main.store.delete(self.task['id'])
            self.main.refresh()
            self.dirty = False
            self.accept()

    def reject(self):
        if self.dirty and QMessageBox.question(self, tr('Discard changes?'), tr('Your changes have not been saved. Discard them?')) != QMessageBox.StandardButton.Yes:
            return
        super().reject()

    def closeEvent(self, event):
        event.ignore()
        self.reject()

class HelpDot(QPushButton):
    def __init__(self, explanation):
        super().__init__('?')
        self.setObjectName('help')
        self.setFixedSize(21, 21)
        self.setToolTip(tr(explanation))
        self.setAccessibleName(tr('About this mode'))
        self.setAccessibleDescription(self.toolTip())
        self.setAutoDefault(False)
        self.clicked.connect(self.show_help)

    def show_help(self):
        QToolTip.showText(self.mapToGlobal(QPoint(self.width(), self.height())), self.toolTip(), self)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self.show_help()

    def focusOutEvent(self, event):
        QToolTip.hideText()
        super().focusOutEvent(event)


class ModeChoices(QFrame):
    def __init__(self, mode):
        super().__init__()
        self.setObjectName('surface')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(3)
        self.group = QButtonGroup(self)
        self.simple = QRadioButton(tr('Simple mode'))
        self.advanced = QRadioButton(tr('Advanced mode'))
        for index, (radio, explanation) in enumerate([
                (self.simple, 'Screenshots, tasks, reminders, and a floating panel.'),
                (self.advanced, 'Adds custom reminder times, source time zones, notes, and export.')]):
            row = QHBoxLayout()
            self.group.addButton(radio, index)
            row.addWidget(radio)
            row.addWidget(HelpDot(explanation))
            row.addStretch()
            layout.addLayout(row)
        (self.advanced if mode == 'advanced' else self.simple).setChecked(True)

    def value(self):
        return 'advanced' if self.advanced.isChecked() else 'simple'


class ModeWelcome(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle('SnapTask')
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(label('Choose how SnapTask works', 'subtitle'))
        layout.addWidget(label('You can switch modes any time in Settings.', 'muted'))
        self.modes = ModeChoices('simple')
        layout.addWidget(self.modes)
        self.start = QCheckBox(tr('Start when I sign in to Windows'))
        self.start.setChecked(startup_enabled())
        self.start.setVisible(sys.platform == 'win32')
        layout.addWidget(self.start)
        self.card = QCheckBox(tr('Open a panel on the right edge at startup'))
        self.card.setChecked(main.store.settings()['startup_card'])
        layout.addWidget(self.card)
        row = QHBoxLayout()
        row.addStretch()
        start = button('Continue', self.accept, True)
        start.setDefault(True)
        row.addWidget(start)
        layout.addLayout(row)

    def accept(self):
        try:
            if not self.start.isHidden():
                set_startup(self.start.isChecked())
            self.main.store.save_settings({'mode': self.modes.value(), 'startup_card': self.card.isChecked()})
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr('Could not save settings'), str(exc))
            return
        self.main.apply_preferences()
        super().accept()


class Settings(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        s = main.store.settings()
        self.setWindowTitle(tr('Settings'))
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(10)
        layout.addWidget(label('Settings', 'subtitle'))
        self.modes = ModeChoices(s['mode'])
        layout.addWidget(self.modes)
        layout.addWidget(label('Display', 'tag'))
        form = QFormLayout()
        self.language_box = QComboBox()
        for code, native_name in LANGUAGES.items():
            self.language_box.addItem(native_name, code)
        self.language_box.setCurrentIndex(max(0, self.language_box.findData(s['language'])))
        self.font_size = QComboBox()
        for size, text in [('small', 'Small'), ('medium', 'Medium'), ('large', 'Large')]:
            self.font_size.addItem(tr(text), size)
        self.font_size.setCurrentIndex(self.font_size.findData(s['text_size']))
        form.addRow(tr('Language'), self.language_box)
        form.addRow(tr('Text size'), self.font_size)
        layout.addLayout(form)
        self.notify = QCheckBox(tr('Enable reminders'))
        self.notify.setChecked(s['notifications'])
        layout.addWidget(self.notify)
        startup_panel = QFrame()
        startup_panel.setObjectName('surface')
        startup = QVBoxLayout(startup_panel)
        startup.setContentsMargins(14, 10, 14, 10)
        startup.addWidget(label('Startup and reminders', 'tag'))
        self.start = QCheckBox(tr('Start when I sign in to Windows'))
        self.start.setChecked(startup_enabled())
        self.start.setEnabled(sys.platform == 'win32')
        self.card = QCheckBox(tr('Open a panel on the right edge at startup'))
        self.card.setChecked(s['startup_card'])
        self.top = QCheckBox(tr('Keep the task card on top'))
        self.top.setChecked(s['always_on_top'])
        self.sound = QCheckBox(tr('Play a sound'))
        self.sound.setChecked(s['sound'])
        for box in (self.start, self.card, self.top):
            startup.addWidget(box)
        layout.addWidget(startup_panel)
        self.advanced_panel = QWidget()
        advanced = QVBoxLayout(self.advanced_panel)
        advanced.setContentsMargins(0, 0, 0, 0)
        advanced.addWidget(self.sound)
        layout.addWidget(self.advanced_panel)
        self.modes.group.idToggled.connect(lambda _, checked: self.update_mode() if checked else None)
        self.update_mode()
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Cancel', self.reject))
        row.addWidget(button('Save', self.save, True))
        layout.addLayout(row)

    def update_mode(self):
        self.advanced_panel.setVisible(self.modes.value() == 'advanced')
        QTimer.singleShot(0, self.adjustSize)

    def save(self):
        try:
            values = {'notifications': self.notify.isChecked(), 'text_size': self.font_size.currentData(),
                      'language': self.language_box.currentData(), 'mode': self.modes.value(),
                      'startup_card': self.card.isChecked(), 'always_on_top': self.top.isChecked()}
            if self.start.isEnabled():
                set_startup(self.start.isChecked())
            if self.modes.value() == 'advanced':
                values['sound'] = self.sound.isChecked()
            self.main.store.save_settings(values)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr('Could not save settings'), str(exc))
            return
        self.main.apply_preferences()
        self.accept()


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget:
            widget.hide()
            widget.deleteLater()


class ReminderCard(QDialog):
    def __init__(self, main, ids=None):
        # Independent tool window: can stay visible when the main window is hidden in the tray.
        super().__init__(None, Qt.WindowType.Tool)
        self.setObjectName('reminderCard')
        self.main, self.ids = (main, ids or [])
        self.signature = None
        self.setWindowIcon(main.windowIcon())
        if not ids:
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if ids or main.store.settings()['always_on_top']:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setWindowTitle(tr('Time to act') if ids else tr('Your next tasks'))
        self.setFixedWidth(326)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(8)
        layout.addWidget(label('Reminder' if ids else 'Up next', 'subtitle'))
        self.content = QVBoxLayout()
        self.content.setSpacing(5)
        layout.addLayout(self.content)
        row = QHBoxLayout()
        row.addWidget(button('Open tasks', self.open_main, True), 1)
        if ids:
            row.addWidget(button('In 10 min', lambda: self.snooze(10)), 1)
        else:
            row.addWidget(button('Dismiss', self.close), 1)
        layout.addLayout(row)
        if ids and main.advanced:
            extra = QHBoxLayout()
            extra.addWidget(button('In 1 hour', lambda: self.snooze(60)), 1)
            extra.addWidget(button('Mark these done', self.complete), 1)
            layout.addLayout(extra)
        self.update_tasks()

    def update_tasks(self):
        if self.ids:
            tasks = [self.main.store.get(i) for i in self.ids]
        else:
            tasks = self.main.store.tasks()
        tasks = [t for t in tasks if t and not t['done']]
        if self.ids and not tasks and self.isVisible():
            self.close()
            return
        moment = now()
        signature = (len(tasks), [(t['title'], *self.main.task_summary(t, moment)) for t in tasks[:3]])
        if signature == self.signature:
            return
        self.signature = signature
        clear_layout(self.content)
        if not tasks:
            self.content.addWidget(label('No upcoming tasks. New tasks will appear here.', 'muted'))
        for title, due, late in signature[1]:
            self.content.addWidget(label(title[:95], 'taskTitle', user_text=True))
            self.content.addWidget(label(due, 'dueLate' if late else 'muted', user_text=True))
        if len(tasks) > 3:
            self.content.addWidget(label(tr('+{count} more in your list', count=len(tasks)-3), 'muted', user_text=True))
        if self.isVisible():
            self.place()

    def place(self):
        screen = self.main.screen() or QApplication.primaryScreen()
        rect = screen.availableGeometry()
        self.adjustSize()
        top = rect.top() + 28
        if self.ids:
            above = [card.frameGeometry().bottom() + 12 for card in self.main.cards
                     if card is not self and card.isVisible()
                     and (not card.ids or self.main.cards.index(card) < self.main.cards.index(self))]
            if above:
                top = min(max(above), max(top, rect.bottom() - self.height() - 22))
        self.move(max(rect.left(), rect.right() - self.width() - 19), top)
        self.show()

    def open_main(self):
        self.main.bring_front()
        self.close()

    def snooze(self, minutes):
        self.main.store.snooze(self.ids, minutes)
        self.main.refresh()
        self.close()

    def complete(self):
        self.main.complete_group(self.ids)
        self.close()


class MainWindow(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        s = store.settings()
        set_language(s['language'])
        QLocale.setDefault(current_locale())
        app = QApplication.instance()
        if not hasattr(app, '_snap_standard_translator'):
            app._snap_standard_translator = StandardButtons(app)
            app.installTranslator(app._snap_standard_translator)
        apply_appearance(app, FONT_SIZES[s['text_size']])
        self.cards, self.quitting = ([], False)
        self.import_dialog = None
        self.welcome = None
        self.recent_done = set()
        self.undo_ids = []
        self.day = now().date()
        self.setWindowTitle('SnapTask ' + APP_VERSION)
        self.setWindowIcon(icon())
        self.resize(940, 635)
        self.setMinimumSize(725, 525)
        central = QWidget()
        central.setObjectName('canvas')
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(icon().pixmap(QSize(34, 34), self.devicePixelRatioF()))
        header.addWidget(logo)
        header.addWidget(label('SnapTask', 'title'))
        self.mode_badge = label('', 'modeBadge')
        header.addWidget(self.mode_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addStretch()
        self.settings_btn = button('Settings', self.settings)
        header.addWidget(self.settings_btn)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(15)
        left = QVBoxLayout()
        left.setSpacing(12)
        capture = QFrame()
        capture.setObjectName('capture')
        cv = QVBoxLayout(capture)
        cv.setContentsMargins(15, 13, 15, 13)
        cv.setSpacing(7)
        head = QHBoxLayout()
        capture_label = label('Add from a screenshot', 'tag')
        capture_label.setWordWrap(False)
        head.addWidget(capture_label)
        head.addStretch()
        ctrl = label('Ctrl+V', 'shortcut')
        head.addWidget(ctrl)
        cv.addLayout(head)
        row = QHBoxLayout()
        self.paste_btn = button('Paste image', self.paste_image, True)
        self.choose_btn = button('Choose image…', self.choose_image)
        row.addWidget(self.paste_btn, 1)
        row.addWidget(self.choose_btn, 1)
        cv.addLayout(row)
        left.addWidget(capture)

        tools = QHBoxLayout()
        segment = QFrame()
        segment.setObjectName('segment')
        segments = QHBoxLayout(segment)
        segments.setContentsMargins(3, 3, 3, 3)
        segments.setSpacing(2)
        self.filter = QButtonGroup(self)
        self.view_buttons = []
        for i, name in enumerate(('To do', 'Done', 'Today')):
            b = button(name)
            b.setCheckable(True)
            b.setObjectName('segmentButton')
            b.setAutoDefault(False)
            self.filter.addButton(b, i)
            segments.addWidget(b)
            self.view_buttons.append(b)
        self.view_buttons[2].setToolTip(tr('Today & overdue'))
        self.view_buttons[0].setChecked(True)
        self.filter.idClicked.connect(self.switch_view)
        tools.addWidget(segment)
        tools.addStretch()
        self.new_btn = button('+ New task', self.new_task)
        tools.addWidget(self.new_btn)
        left.addLayout(tools)
        self.list = QListWidget()
        self.list.setAccessibleName(tr('Tasks'))
        self.list.setSpacing(3)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.itemActivated.connect(lambda item: self.open_task(item.data(Qt.ItemDataRole.UserRole)))
        self.empty = label('', 'muted')
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.list)
        self.stack.addWidget(self.empty)
        left.addWidget(self.stack, 1)

        self.toast = QFrame()
        self.toast.setObjectName('toast')
        toast_row = QHBoxLayout(self.toast)
        toast_row.setContentsMargins(10, 4, 6, 4)
        self.toast_text = label('', 'muted')
        toast_row.addWidget(self.toast_text, 1)
        self.undo_btn = button('Undo', self.undo_complete)
        self.undo_btn.setObjectName('link')
        toast_row.addWidget(self.undo_btn)
        self.dismiss_btn = button('×', self.dismiss_completed)
        self.dismiss_btn.setObjectName('link')
        self.dismiss_btn.setAccessibleName(tr('Dismiss'))
        toast_row.addWidget(self.dismiss_btn)
        self.toast.hide()
        left.addWidget(self.toast)
        body.addLayout(left, 3)

        self.next_panel = QFrame()
        self.next_panel.setObjectName('surface')
        self.next_panel.setMinimumWidth(242)
        side = QVBoxLayout(self.next_panel)
        side.setContentsMargins(15, 15, 15, 14)
        side.setSpacing(9)
        side.addWidget(label('Up next', 'subtitle'))
        self.next_content = QVBoxLayout()
        self.next_content.setSpacing(7)
        side.addLayout(self.next_content)
        side.addStretch()
        self.edge_btn = button('Open floating panel', self.show_card)
        self.edge_btn.setObjectName('link')
        side.addWidget(self.edge_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self.next_signature = None
        body.addWidget(self.next_panel, 2)
        layout.addLayout(body, 1)

        lower = QHBoxLayout()
        self.stats = label('', 'muted')
        lower.addWidget(self.stats, 1)
        self.more_btn = button('More')
        menu = QMenu(self.more_btn)
        self.export_action = menu.addAction(tr('Export tasks…'), self.export)
        self.text_action = menu.addAction(tr('Paste notice text…'), self.import_text)
        self.more_separator = menu.addSeparator()
        menu.addAction(tr('Quit SnapTask'), self.quit_app)
        self.more_btn.setMenu(menu)
        lower.addWidget(self.more_btn)
        self.quit_btn = button('Quit SnapTask', self.quit_app)
        self.quit_btn.setObjectName('link')
        lower.addWidget(self.quit_btn)
        layout.addLayout(lower)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(icon(), self)
            self.tray.setToolTip('SnapTask')
            menu = QMenu(self)
            menu.addAction(tr('Open tasks'), self.bring_front)
            self.tray_edge_action = menu.addAction(tr('Open floating panel'), self.show_card)
            menu.addAction(tr('Settings'), self.settings)
            menu.addAction(tr('Quit SnapTask'), self.quit_app)
            self.tray.setContextMenu(menu)
            self.tray_menu = menu
            self.tray.activated.connect(lambda reason: self.bring_front() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_reminders)
        self.timer.start(15000)
        app.installEventFilter(self)
        self.apply_preferences()
        QTimer.singleShot(1800, self.check_reminders)

    @property
    def advanced(self):
        return self.store.settings()['mode'] == 'advanced'

    def show_welcome(self):
        if self.store.settings()['mode'] in ('simple', 'advanced') or self.welcome:
            return
        self.welcome = ModeWelcome(self)
        self.welcome.finished.connect(self.finish_welcome)
        self.welcome.open()

    def finish_welcome(self, result):
        self.welcome.deleteLater()
        self.welcome = None
        if result == QDialog.DialogCode.Accepted and self.store.settings()['startup_card']:
            self.show_card()

    def apply_preferences(self, code=None):
        s = self.store.settings()
        set_language(code or s['language'])
        QLocale.setDefault(current_locale())
        apply_appearance(QApplication.instance(), FONT_SIZES[s['text_size']])
        advanced = self.advanced
        for widget in (self.view_buttons[2], self.more_btn):
            widget.setVisible(advanced)
        self.quit_btn.setVisible(not advanced)
        for action in (self.export_action, self.text_action, self.more_separator):
            action.setVisible(advanced)
        if not advanced and self.filter.checkedId() == 2:
            self.view_buttons[0].setChecked(True)
            self.active_view = 0
        translate_tree(self)
        self.list.setAccessibleName(tr('Tasks'))
        self.dismiss_btn.setAccessibleName(tr('Dismiss'))
        if self.tray:
            translate_tree(self.tray_menu)
        self.mode_badge.setText(tr('Advanced mode' if advanced else 'Simple mode'))
        previews = sorted((list(card.ids) for card in self.cards if card.isVisible()), key=bool)
        for card in list(self.cards):
            card.close()
        self.next_signature = None
        self.refresh()
        for ids in previews:
            self.show_card(ids or None)

    def change_language(self, code):
        self.apply_preferences(code)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show and isinstance(obj, (QDialog, QMainWindow)):
            translate_tree(obj)
        if event.type() == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.Paste):
            active = QApplication.activeWindow()
            if active is not None and (active is self or active is self.import_dialog):
                image = clipboard_image()
                if image is not None:
                    if self.import_dialog and self.import_dialog.isVisible():
                        self.import_dialog.set_image(image)
                    else:
                        QTimer.singleShot(0, lambda img=image: self.import_image(img))
                    return True
        return super().eventFilter(obj, event)

    def switch_view(self, view):
        if view == getattr(self, "active_view", 0):
            return
        self.active_view = view
        self.recent_done.clear()
        self.refresh()
        if self.stack.currentWidget() is self.list:
            self.list.scrollToTop()

    def refresh(self):
        if self.quitting:
            return
        tasks = self.store.tasks()
        moment = now()
        self.day = moment.date()
        active = [t for t in tasks if not t['done']]
        self.stats.setText(tr('{count} to do · Saved on this computer', count=len(active)))
        saved_scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        view = self.filter.checkedId()
        if view == 1:
            rows = sorted((t for t in tasks if t['done']), key=lambda t: t['updated_at'], reverse=True)
        else:
            rows = [t for t in tasks if not t['done'] or t['id'] in self.recent_done]
            rows.sort(key=lambda t: t['created_at'], reverse=True)
            rows.sort(key=lambda t: (not t['due_at'], t['due_at'] or ''))
        for t in rows:
            due = parse_stamp(t['due_at']) if t['due_at'] else None
            if view == 2 and (not due or due.astimezone().date() > moment.date()):
                continue
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, t['id'])
            item.setData(Qt.ItemDataRole.AccessibleTextRole, t['title'])
            item.setSizeHint(QSize(1, max(65, QFontMetrics(QApplication.font()).height() * 2 + 27)))
            row = QFrame()
            row.setObjectName('completedRow' if t['done'] else 'taskRow')
            line = QHBoxLayout(row)
            line.setContentsMargins(11, 8, 9, 8)
            line.setSpacing(8)
            done = QCheckBox()
            done.setObjectName('completeBox')
            action = tr('Move back to To do' if t['done'] else 'Mark done')
            done.setToolTip(action)
            done.setAccessibleName(action + ': ' + t['title'])
            done.setChecked(bool(t['done']))
            done.toggled.connect(lambda checked, task_id=t['id']: self.toggle_done(task_id, checked))
            line.addWidget(done)
            body = QVBoxLayout()
            body.setSpacing(3)
            title = label(t['title'][:100] + ('…' if len(t['title']) > 100 else ''),
                          'completedTitle' if t['done'] else 'taskTitle', user_text=True)
            title.setToolTip(t['title'])
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            title.setMaximumHeight(max(20, QFontMetrics(QApplication.font()).height() * 2 + 2))
            if t['done']:
                strike = title.font()
                strike.setStrikeOut(True)
                title.setFont(strike)
            body.addWidget(title)
            summary, late = self.task_summary(t, moment)
            if t['done']:
                summary = tr('Marked complete')
            elif self.advanced and t['reminder_at']:
                summary += tr(' · Reminder on')
            meta = label(summary, 'dueLate' if late and not t['done'] else 'muted', user_text=True)
            meta.setWordWrap(False)
            meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            body.addWidget(meta)
            line.addLayout(body, 1)
            edit = button('Edit', lambda _, task_id=t['id']: self.open_task(task_id))
            edit.setObjectName('link')
            line.addWidget(edit)
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.list.verticalScrollBar().setValue(saved_scroll)
        self.empty.setText(tr('No completed tasks yet.' if view == 1 else
                              'Nothing due today.' if view == 2 else
                              'No tasks yet. Paste a screenshot or add a task.'))
        self.stack.setCurrentWidget(self.list if self.list.count() else self.empty)
        if self.undo_ids:
            self.toast_text.setText(tr('Task completed.' if len(self.undo_ids) == 1 else 'Tasks completed.'))
        self.toast.setVisible(bool(self.undo_ids))
        self.refresh_next(active, moment)
        for card in self.cards[:]:
            card.update_tasks()

    @staticmethod
    def task_summary(task, moment):
        due = parse_stamp(task['due_at']) if task['due_at'] else None
        if not due:
            return tr('No time set'), False
        late = due < moment and not task['done']
        return (tr('Overdue · ') if late else '') + display_time(task['due_at']), late

    def refresh_next(self, active, moment):
        signature = [(t['id'], t['title'], *self.task_summary(t, moment)) for t in active[:3]]
        if signature == self.next_signature:
            return
        self.next_signature = signature
        clear_layout(self.next_content)
        if not signature:
            empty = label('No upcoming tasks. New tasks will appear here.', 'muted')
            self.next_content.addWidget(empty)
            empty.show()
            return
        for _, title, due, late in signature:
            mini = QFrame()
            mini.setObjectName('nextRow')
            body = QVBoxLayout(mini)
            body.setContentsMargins(9, 8, 9, 8)
            body.setSpacing(4)
            name = label(title[:66] + ('…' if len(title) > 66 else ''), 'taskTitle', user_text=True)
            name.setToolTip(title)
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            name.setMinimumHeight(QFontMetrics(QApplication.font()).height())
            body.addWidget(name)
            body.addWidget(label(due, 'dueLate' if late else 'muted', user_text=True))
            self.next_content.addWidget(mini)
            mini.show()
        # The sidebar is intentionally a short glance, while the full list remains on the left.

    def toggle_done(self, task_id, done):
        self.store.complete(task_id, done)
        if done:
            self.recent_done.add(task_id)
            self.undo_ids = [task_id]
        else:
            self.recent_done.discard(task_id)
            self.undo_ids = [i for i in self.undo_ids if i != task_id]
        QTimer.singleShot(0, self.refresh)

    def complete_group(self, task_ids):
        self.undo_ids = []
        for task_id in task_ids:
            task = self.store.get(task_id)
            if task and not task['done']:
                self.store.complete(task_id)
                self.recent_done.add(task_id)
                self.undo_ids.append(task_id)
        self.refresh()

    def undo_complete(self):
        for task_id in self.undo_ids:
            self.store.complete(task_id, False)
            self.recent_done.discard(task_id)
        self.undo_ids.clear()
        self.refresh()

    def dismiss_completed(self):
        self.recent_done.clear()
        self.undo_ids.clear()
        self.refresh()

    def new_task(self):
        dialog = TaskDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def open_task(self, task_id):
        task = self.store.get(task_id)
        if task:
            dialog = TaskDialog(self, task=task)
            dialog.exec()
            dialog.deleteLater()

    def paste_image(self):
        image = clipboard_image()
        if image is None:
            QMessageBox.information(self, tr('No image to paste'), tr('Copy an image or take a screenshot with Win+Shift+S, then paste it here.'))
        else:
            self.import_image(image)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('Choose a screenshot'), '', tr('Images (*.png *.jpg *.jpeg)'))
        if path:
            try:
                if Path(path).stat().st_size > 10 * 1024 * 1024:
                    raise ValueError(tr('Use an image file smaller than 10 MB.'))
                image = QImage(path)
                if image.isNull():
                    raise ValueError(tr('This is not a valid PNG or JPG image.'))
                self.import_image(image)
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, tr('Could not open image'), str(exc))

    def import_image(self, image=None):
        if self.import_dialog and self.import_dialog.isVisible():
            if image is not None:
                self.import_dialog.set_image(image)
            self.import_dialog.raise_()
            return
        dialog = ImportDialog(self, image)
        self.import_dialog = dialog
        if image is not None and sys.platform == 'win32' and not self.advanced:
            QTimer.singleShot(0, lambda: dialog.extract(smart=True))
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                editor = TaskDialog(self, extracted=dialog.selected)
                editor.exec()
                editor.deleteLater()
        finally:
            self.import_dialog = None
            dialog.deleteLater()

    def import_text(self):
        self.import_image()

    def settings(self):
        dialog = Settings(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.check_reminders()
        dialog.deleteLater()

    def show_card(self, ids=None):
        if isinstance(ids, bool):
            ids = None
        for existing in list(self.cards):
            if not existing.ids and (not ids):
                existing.update_tasks()
                existing.place()
                existing.raise_()
                return existing
        card = ReminderCard(self, ids)
        self.cards.append(card)
        card.finished.connect(lambda _: self.remove_card(card))
        card.place()
        if not ids:
            for alert in self.cards:
                if alert.ids and alert.isVisible():
                    alert.place()
        return card

    def remove_card(self, card):
        if card in self.cards:
            self.cards.remove(card)
        card.deleteLater()

    def check_reminders(self):
        if self.quitting:
            return
        if self.day != now().date():
            self.refresh()
        else:
            moment = now()
            active = [t for t in self.store.tasks() if not t['done']]
            self.refresh_next(active, moment)
        if not self.store.settings()['notifications']:
            return
        tasks = self.store.due_reminders()
        if tasks:
            ids = [t['id'] for t in tasks]
            self.show_card(ids)
            self.store.mark_delivered(ids)
            if self.advanced and self.store.settings()['sound']:
                QApplication.beep()

    def bring_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.show_welcome()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, tr('Export tasks'), 'SnapTask_Tasks.txt', tr('Text files (*.txt)'))
        if path:
            try:
                Path(path).write_text(self.store.export_text(), encoding='utf-8-sig')
            except OSError:
                QMessageBox.warning(self, tr('Export failed'), tr('Choose a folder you can write to.'))

    def quit_app(self):
        if QApplication.activeModalWidget():
            QMessageBox.information(self, tr('Close the dialog first'), tr('Finish or cancel the current task before quitting.'))
            return
        self.quitting = True
        QApplication.quit()

    def closeEvent(self, event):
        if self.quitting:
            event.accept()
        elif self.tray:
            event.ignore()
            self.hide()
            if not self.store.settings().get('close_explained_v2', False):
                self.tray.showMessage(tr('SnapTask is still running'), tr('Reminders stay on. Open SnapTask from the tray, or choose Quit to stop it.'))
                self.store.save_settings({'close_explained_v2': True})
        else:
            self.quitting = True
            event.accept()
            QApplication.quit()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--background', action='store_true')
    args = parser.parse_args()
    configure_display()
    app = QApplication(sys.argv)
    app.setApplicationName('SnapTask')
    app.setOrganizationName('SnapTask')
    store = Store()
    set_language(store.settings()['language'])
    apply_appearance(app, FONT_SIZES[store.settings()['text_size']])
    app.setWindowIcon(icon())
    app.setQuitOnLastWindowClosed(False)
    name = 'snaptask-' + hashlib.sha256(str(store.directory.resolve()).encode()).hexdigest()[:16]
    client = QLocalSocket()
    client.connectToServer(name)
    if client.waitForConnected(400):
        client.write(b'show')
        client.waitForBytesWritten(500)
        return 0
    instance_lock = QLockFile(str(store.directory / 'app.lock'))
    instance_lock.setStaleLockTime(0)
    if not instance_lock.tryLock(100):
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)
    window = MainWindow(store)

    def activate():
        socket = server.nextPendingConnection()
        if socket:
            socket.disconnectFromServer()
            socket.deleteLater()
        window.bring_front()
    server.newConnection.connect(activate)
    if not args.background or not window.tray:
        window.show()
        QTimer.singleShot(0, window.show_welcome)
    if store.settings()['mode'] in ('simple', 'advanced') and store.settings()['startup_card']:
        QTimer.singleShot(700, window.show_card)
    app.aboutToQuit.connect(store.db.close)
    return app.exec()
