"""SnapTask's persistence, extraction and reminder logic; UI-independent."""
from __future__ import annotations
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from i18n import formatted_time, tr
from notice_fields import clean_line, date_like, event_clock, exact_date, exact_time, field, time_zone, zone_values
APP_VERSION = '0.5.2'
FONT_SIZES = {'small': 11, 'medium': 12, 'large': 14}
LEGACY_AI_KEYS = ('api_base', 'model', 'protected_key', 'api_key')
KINDS = ['报名截止', '提交截止', '活动时间', '其他事项']

def now():
    return datetime.now().astimezone()

def parse_stamp(value):
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError(tr('The date is missing a time zone.'))
    return dt

def stamp(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec='seconds')

def data_directory():
    override = os.environ.get('SNAPTASK_DATA_DIR')
    if override:
        return Path(override)
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'SnapTask'
    return Path.home() / '.local' / 'share' / 'SnapTask'

def display_time(value):
    return formatted_time(parse_stamp(value)) if value else tr('No date yet')

class Store:

    def __init__(self, directory=None):
        self.directory = Path(directory or data_directory())
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.directory / 'tasks.sqlite3')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript("\n            CREATE TABLE IF NOT EXISTS tasks (\n                id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,\n                due_at TEXT, reminder_at TEXT, delivered_at TEXT,\n                location TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',\n                evidence TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0,\n                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);\n            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);\n        ")
        # Version 0.4 only reads screenshots on-device. Remove old connection settings.
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if 'reminder_preset' not in {r['name'] for r in self.db.execute('PRAGMA table_info(tasks)')}:
                self.db.execute('ALTER TABLE tasks ADD COLUMN reminder_preset TEXT')
            self.db.executemany('DELETE FROM settings WHERE key=?', [(k,) for k in LEGACY_AI_KEYS])

    def settings(self):
        defaults = {'startup_card': False, 'sound': False, 'always_on_top': False,
                    'notifications': True, 'text_size': 'medium', 'language': 'en', 'mode': None}
        saved = {row['key']: json.loads(row['value']) for row in self.db.execute('SELECT * FROM settings')}
        defaults.update(saved)
        if 'text_size' not in saved and isinstance(saved.get('font_size'), (int, float)):
            old_size = saved['font_size']
            defaults['text_size'] = 'small' if old_size < 12 else 'large' if old_size >= 14 else 'medium'
        if defaults['text_size'] not in FONT_SIZES:
            defaults['text_size'] = 'medium'
        return defaults

    def save_settings(self, values):
        if any(k in values for k in LEGACY_AI_KEYS):
            raise ValueError('SnapTask no longer stores AI connection settings.')
        with self.db:
            self.db.executemany('INSERT OR REPLACE INTO settings VALUES (?, ?)', [(k, json.dumps(v, ensure_ascii=False)) for k, v in values.items()])

    def save_task(self, task):
        task = dict(task)
        title = task.get('title', '').strip()
        if not title:
            raise ValueError(tr('Please enter a task title.'))
        if task.get('reminder_at') and (not task.get('due_at')):
            raise ValueError(tr('Confirm a date and time before adding a reminder.'))
        for field in ('due_at', 'reminder_at'):
            if task.get(field):
                task[field] = stamp(parse_stamp(task[field]))
        task_id = task.get('id') or uuid.uuid4().hex
        old = self.get(task_id)
        delivered = old['delivered_at'] if old else None
        if not old or task.get('reminder_at') != old['reminder_at']:
            delivered = None
        fields = {'id': task_id, 'title': title[:300], 'kind': task.get('kind', KINDS[-1]), 'due_at': task.get('due_at'), 'reminder_at': task.get('reminder_at'), 'delivered_at': delivered, 'location': task.get('location', ''), 'notes': task.get('notes', ''), 'evidence': task.get('evidence', ''), 'done': int(bool(task.get('done', False))), 'created_at': old['created_at'] if old else stamp(now()), 'updated_at': stamp(now())}
        if not fields['reminder_at']:
            fields['reminder_preset'] = None
        elif 'reminder_preset' in task:
            fields['reminder_preset'] = task['reminder_preset']
        else:
            fields['reminder_preset'] = old['reminder_preset'] if old and old['reminder_at'] == fields['reminder_at'] else None
        columns = list(fields)
        with self.db:
            self.db.execute(f"INSERT OR REPLACE INTO tasks ({','.join(columns)}) VALUES ({','.join(('?' for _ in columns))})", [fields[k] for k in columns])
        return task_id

    def get(self, task_id):
        row = self.db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        return dict(row) if row else None

    def tasks(self):
        return [dict(row) for row in self.db.execute('SELECT * FROM tasks ORDER BY done, due_at IS NULL, due_at, created_at DESC')]

    def due_reminders(self, moment=None):
        moment = moment or now()
        return [t for t in self.tasks() if not t['done'] and t['reminder_at'] and (not t['delivered_at']) and (parse_stamp(t['reminder_at']) <= moment)]

    def mark_delivered(self, task_ids, moment=None):
        with self.db:
            self.db.executemany('UPDATE tasks SET delivered_at=? WHERE id=?', [(stamp(moment or now()), i) for i in task_ids])

    def complete(self, task_id, done=True):
        with self.db:
            self.db.execute('UPDATE tasks SET done=?,updated_at=? WHERE id=?', (int(done), stamp(now()), task_id))

    def snooze(self, task_ids, minutes=10, moment=None):
        reminder = stamp((moment or now()) + timedelta(minutes=minutes))
        with self.db:
            self.db.executemany('UPDATE tasks SET reminder_at=?,delivered_at=NULL,reminder_preset=NULL WHERE id=? AND done=0', [(reminder, i) for i in task_ids])

    def delete(self, task_id):
        with self.db:
            self.db.execute('DELETE FROM tasks WHERE id=?', (task_id,))

    def export_text(self, tasks=None):
        names = dict(zip(KINDS, [tr('Registration deadline'), tr('Submission deadline'), tr('Event time'), tr('Other')]))
        lines = [tr('SnapTask · My tasks'), tr('Times use your computer time zone.'), '']
        for t in self.tasks() if tasks is None else tasks:
            lines += [f"{(tr('[Done]') if t['done'] else tr('[To do]'))} {t['title']}", tr('Type') + f": {names.get(t['kind'], t['kind'])} | " + tr('When') + f": {display_time(t['due_at'])}", tr('Location') + f": {t['location'] or tr('Not specified')}", t['notes'], '']
        return '\n'.join(lines)
QUOTED_TITLE = re.compile(r'[「『“](.{1,70}?)[」』”]')
ALREADY_REGISTERED = re.compile(r'已.{0,12}(?:登記|登记|報名|报名|註冊|注册)|already (?:signed up|registered)', re.I)
CANCELLED = re.compile(r'(?:取消|暫停舉行|暂停举行|不再舉行|不再举行|cancelled|canceled|will not take place)', re.I)
REGISTRATION = re.compile(r'报名|報名|登記|登记|register|registration|申请|申請', re.I)
SUBMISSION = re.compile(r'提交|缴交|繳交|交作业|交功課|submission|submit|due|deadline|截止', re.I)


def _notice_item(title, kind, date, time, zone, location, evidence, end_time=''):
    pending = []
    if not date:
        pending.append(tr('Confirm the full date and year.'))
    if not time:
        pending.append(tr('No exact time was given. Choose a time before scheduling.'))
    if not zone:
        pending.append(tr('The source does not specify a time zone.'))
    return {'title': title, 'kind': kind, 'date': date, 'time': time, 'end_time': end_time,
            'timezone': zone, 'location': location, 'evidence': evidence, 'actions': [], 'uncertainties': pending}


def _notice_kind(line):
    if REGISTRATION.search(line) and not ALREADY_REGISTERED.search(line):
        return KINDS[0]
    if SUBMISSION.search(line):
        return KINDS[1]
    return KINDS[2]


def _candidate_title(line):
    if not line or field(line) or not any(ch.isalnum() for ch in line) or date_like(line):
        return ''
    match = QUOTED_TITLE.search(line)
    title = match[1] if match else line
    return title.strip(' :;!。')[:100]


def grouped_notices(text):
    """Keep adjacent Date / Time / Venue fields together as one notice."""
    rows = [s.strip() for s in text.splitlines() if any(ch.isalnum() for ch in s)]
    cleaned = [clean_line(row) for row in rows]
    consumed, items = set(), []
    i = 0
    while i < len(rows):
        tags = {}
        start = i
        while i < len(rows) and (label := field(cleaned[i])) and label[0] not in tags:
            tags[label[0]] = label[1]
            i += 1
        if 'date' in tags and 'time' in tags and date_like(tags['date']):
            heading = start - 1
            title = _candidate_title(cleaned[heading]) if heading >= 0 and heading not in consumed else ''
            first = heading if title else start
            consumed.update(range(first, i))
            if title and CANCELLED.search(cleaned[heading]):
                continue
            kind = _notice_kind(cleaned[heading]) if title else KINDS[2]
            clock, end = event_clock(tags['time'])
            evidence = '\n'.join(rows[first:i])
            if len(zone_values(evidence)) > 1:
                clock = end = ''
            items.append(_notice_item(title or tr('Task to review'), kind, exact_date(tags['date']),
                                      clock, time_zone(evidence), tags.get('place', '')[:120], evidence, end))
        if i == start:
            i += 1
    return items, '\n'.join(row for i, row in enumerate(rows) if i not in consumed)


def local_extract(text):
    """Offline structured-field reader with a conservative basic fallback."""
    if not text.strip():
        raise ValueError(tr('No text found. Try a clearer screenshot or paste the notice text.'))
    items, rest = grouped_notices(text)
    lines = rest.splitlines()
    title = next((t for line in lines if (t := _candidate_title(clean_line(line)))), tr('Task to review'))
    for original in lines:
        line = clean_line(original)
        label = field(line)
        if not (label or REGISTRATION.search(line) or SUBMISSION.search(line) or
                any(k in line.lower() for k in ('活动', '活動', 'event', '工作坊', 'workshop')) or date_like(line)):
            continue
        date_value, time_value = exact_date(line), exact_time(line)
        if not (date_value or time_value or re.search(r'\d{1,2}月\d{1,2}|明天|下周|下週|tomorrow', line, re.I)):
            continue
        items.append(_notice_item(title, _notice_kind(line) if not label else KINDS[2],
                                  date_value, time_value, time_zone(line), '', original))
    if not items and (lines or not any(ch.isalnum() for ch in text)):
        items = [{'title': title, 'kind': KINDS[-1], 'date': '', 'time': '', 'timezone': '',
                  'location': '', 'evidence': text[:3000], 'actions': [],
                  'uncertainties': [tr('No complete date found. Please confirm the task and time.')]}]
    return {'items': items[:15], 'mode': tr('Check the date before saving.')}


def extracted_time(item):
    """Resolve an explicit source offset, using the computer clock if omitted.

    Ambiguous abbreviations such as CST need manual confirmation and entry.
    """
    if not item['date'] or not item['time']:
        return None
    source = item['timezone'].upper()
    zones = {'HKT': 8, '香港时间': 8, '北京时间': 8, 'EST': -5, 'EDT': -4,
             'PST': -8, 'PDT': -7, 'UTC': 0, 'GMT': 0}
    try:
        parsed = datetime.fromisoformat(item['date'] + 'T' + item['time'])
        if not source:
            return parsed.astimezone()
        if source in zones:
            return parsed.replace(tzinfo=timezone(timedelta(hours=zones[source])))
        offset = re.fullmatch(r'(?:UTC|GMT)([+-])(\d{1,2})(?::([0-5]\d))?', source)
        if offset and int(offset[2]) < 24:
            minutes = (int(offset[2]) * 60 + int(offset[3] or 0)) * (1 if offset[1] == '+' else -1)
            return parsed.replace(tzinfo=timezone(timedelta(minutes=minutes)))
    except ValueError:
        pass
    return None


def select_ocr_text(candidates):
    """Prefer a second OCR reading only if it preserves stronger notice evidence."""
    def score(text):
        items, _ = grouped_notices(text)
        block = max((6 + 3 * bool(item['date']) + 3 * bool(item['time']) + 2 * bool(item['location'])
                     + bool(QUOTED_TITLE.search(item['evidence'])) for item in items), default=0)
        fields = {label[0] for row in text.splitlines() if (label := field(clean_line(row)))}
        return block + 2 * len(fields) + bool(exact_date(text)) + bool(exact_time(text))

    readings = [candidate.strip() for candidate in candidates if isinstance(candidate, str) and candidate.strip()]
    if not readings:
        return ''
    first = readings[0]
    best = max(readings, key=score)
    return best if score(best) >= score(first) + 2 else first


def windows_ocr(path):
    if sys.platform != 'win32':
        raise ValueError(tr('Reading screenshots is available on Windows. You can still add the task manually.'))
    ps_script = Path(__file__).parent / 'assets' / 'windows_ocr.ps1'
    ps = Path(os.environ.get('SystemRoot', 'C:\\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(ps), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(ps_script), '-ImagePath', str(Path(path).resolve())], capture_output=True, timeout=45, creationflags=134217728)
    if result.returncode:
        raise ValueError(tr('Windows could not read this image. Try a clearer screenshot or add the task manually.'))
    try:
        candidates = json.loads(result.stdout.decode('utf-8-sig'))
        text = select_ocr_text(candidates) if isinstance(candidates, list) else ''
    except (UnicodeError, ValueError):
        text = ''
    if not text:
        raise ValueError(tr('No text found. Please try a clearer screenshot.'))
    return text

def startup_command():
    if getattr(sys, 'frozen', False):
        return subprocess.list2cmdline([sys.executable, '--background'])
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    return subprocess.list2cmdline([str(pythonw if pythonw.exists() else sys.executable), str(Path(__file__).parent / 'app.py'), '--background'])

def startup_enabled():
    if sys.platform != 'win32':
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Software\\Microsoft\\Windows\\CurrentVersion\\Run') as key:
            winreg.QueryValueEx(key, 'SnapTask')
            return True
    except OSError:
        return False

def set_startup(enabled):
    if sys.platform != 'win32':
        if enabled:
            raise ValueError(tr('Start on sign-in is only available on Windows.'))
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, 'Software\\Microsoft\\Windows\\CurrentVersion\\Run') as key:
        if enabled:
            winreg.SetValueEx(key, 'SnapTask', 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, 'SnapTask')
            except FileNotFoundError:
                pass

