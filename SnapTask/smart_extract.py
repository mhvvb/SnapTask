"""Offline task classification and source-based field extraction."""
from __future__ import annotations
import json
import re
import unicodedata

from action_model import CJK_SPACE, predict
from core import KINDS, grouped_notices
from notice_fields import clock_tokens, date_values, time_zone, zone_values
from i18n import tr

KINDS_BY_KEY = dict(zip(('register', 'submit', 'attend', 'other'), KINDS))
SEPARATOR = re.compile(r'\n+|[；;。！？]|(?<=[!?])\s+|(?<=[.])\s+(?=[A-Z])|'
                       r'[,，]\s*(?=(?:然后|然後|另外|再请|再請|请(?!勿)|請(?!勿)|接着|接著|(?:then|also|please)\b))', re.I)
DETAIL = re.compile(r'^(?:截止(?:日期|时间)?|日期|[时時][间間]|地点|地點|场地|場地|教室|due(?: date)?|deadline|date|time|venue|room|location)\s*[:：]', re.I)
LABELS = dict(zip('SRAT', ('submit', 'register', 'attend', 'other')))
ACTION = re.compile(r'(?:请于|请|請於|請|务必|務必|记得|記得|须|須|需|必须|必須|上传|上傳|提交|交回|递交|遞交|补交|補交|报名|報名|登记|登記|申请|申請|参加|參加|出席|签到|簽到|携带|攜帶|帶上|带上|\b(?:submit|upload|register|apply|attend|join|bring|review|reply|complete|prepare|must|please)\b)', re.I)
# Explicit status and negation safeguards. Ambiguous language is left to the classifier.
BACKGROUND = re.compile(r'(?:将(?:会)?(?:发布|发放|公布)|將(?:會)?(?:發佈|發放|公佈)|已(?:确认|確認|截止|上传|上傳|取消)|另行通知|(?:老师|教師|老師|助教|主办方|主辦方)(?:会|會|将|將)|(?:will|to) be (?:released|posted|published|distributed)|(?:is|was|has been) (?:cancelled|canceled|postponed|closed)|for (?:your )?information only)', re.I)
NEGATED = re.compile(r"(?:暂不需要|暫不需要|不需要|无需|無需|毋須|不用|请勿|請勿|不要(?!忘)|\b(?:do not|don['’]t)(?!\s+forget\s+to)\b|does not need to|no need to|not required to|optional and no action)", re.I)
# Explicit submission requests that a small model can miss amid unseen nouns or a noisy date.
SUBMISSION_REQUEST = re.compile(r'(?:^(?:上传|上傳|提交|递交|遞交|补交|補交)|'
                                r'(?:请|請|务必|務必|须|須|前)\s*[^,，]{0,22}(?:上传|上傳|提交|递交|遞交|补交|補交))')
PLACE = re.compile(r'(?:[到在](?:\s*))((?:[^，,;。\d]{0,22}?(?:图书馆|圖書館|会议室|會議室|课室|課室|教学楼|教學樓|室|馆|館|楼|樓))(?:\s*[A-Za-z]?\d{1,5})?)|\b((?i:Library|Room|Lab|Lecture Hall|Building|Auditorium)\s+[A-Za-z]?\d{1,5}|(?:(?!HKT\b|UTC\b|GMT\b|EST\b|PST\b)[A-Z][a-z][\w-]*\s+){1,3}(?:Library|Auditorium))\b')


CONTINUATION_TAIL = re.compile(r'(?:,\s*|\b(?:at|on|by|in|to|for|of|from|with|and|or|before|until|till))$', re.I)
LIST_MARKER = re.compile(r'^(?:[-•*·]|\d+[.)、])\s*')


def _unwrap_lines(text):
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            lines.append('')
            continue
        if (lines and lines[-1]
                and not re.search(r'[.!?。！？;；:：]$', lines[-1])
                and not DETAIL.match(lines[-1])
                and not DETAIL.match(line)
                and not LIST_MARKER.match(line)
                and (re.match(r'^[a-z]', line)
                     or (CONTINUATION_TAIL.search(lines[-1]) and not ACTION.match(line)))):
            lines[-1] = f'{lines[-1]} {line}'
        else:
            lines.append(line)
    return '\n'.join(lines)


def clauses(text):
    normalized = _unwrap_lines(unicodedata.normalize('NFKC', text[:4800]))
    return [p.strip() for p in SEPARATOR.split(normalized) if p.strip()][:36]


def _compact(text):
    return ''.join(text.split()).casefold()


def _single(values):
    unique = {v for v in values if v}
    return next(iter(unique)) if len(unique) == 1 else ''


def assemble_tasks(text_parts, output):
    """Invalid model responses fail closed; no time or place is trusted from the model."""
    value = str(output).strip()
    if value.startswith('```') and value.endswith('```'):
        value = re.sub(r'^```(?:json)?\s*|\s*```$', '', value, flags=re.I)
    try:
        records = json.loads(value)['tasks']
    except (ValueError, TypeError, KeyError):
        raise ValueError('The model returned an invalid task list.') from None
    if not isinstance(records, list):
        raise ValueError('The model returned an invalid task list.')
    tasks, used = [], set()
    for record in records[:6]:
        if not isinstance(record, dict) or type(record.get('line')) is not int:
            continue
        index = record['line'] - 1
        kind = KINDS_BY_KEY.get(str(record.get('kind', '')).lower())
        if not kind or not 0 <= index < len(text_parts) or index in used or DETAIL.match(text_parts[index]):
            continue
        raw_title = record.get('title')
        title = ' '.join(raw_title.split())[:100] if isinstance(raw_title, str) else ''
        if not title:
            continue
        # Keep the title traceable to the source, ignoring OCR spacing.
        if _compact(title) not in _compact(text_parts[index]):
            title = text_parts[index][:100]
        evidence_lines = [text_parts[index]]
        for part in text_parts[index + 1:index + 3]:
            if not DETAIL.match(part):
                break
            evidence_lines.append(part)
        evidence = '\n'.join(evidence_lines)
        explicit_date = _single(date_values(evidence))
        zone = time_zone(evidence)
        explicit_time = _single(hit[2] for hit in clock_tokens(evidence)[1])
        if len(zone_values(evidence)) > 1:
            explicit_time = ''
        place = record.get('place')
        place = ' '.join(place.split())[:120] if isinstance(place, str) else ''
        if place and _compact(place) not in _compact(evidence):
            place = ''
        if not place:
            match = re.search(r'(?:^|\n)\s*(?:地点|地點|场地|場地|教室|venue|room|location)\s*:\s*([^\n]+)', evidence, re.I)
            place = match[1].strip()[:120] if match else ''
        warnings = []
        if not explicit_date:
            warnings.append(tr('Confirm the full date and year.'))
        if not explicit_time:
            warnings.append(tr('No exact time was given. Choose a time before scheduling.'))
        if not zone:
            warnings.append(tr('The source does not specify a time zone.'))
        used.add(index)
        tasks.append((index, {'title': title, 'kind': kind, 'date': explicit_date,
                      'time': explicit_time, 'timezone': zone, 'location': place,
                      'evidence': evidence, 'actions': [], 'uncertainties': warnings}))
    if records and not tasks:
        raise ValueError('The model returned no verifiable tasks.')
    return [task for _, task in sorted(tasks)]


def _generate(parts):
    tasks = []
    for index, part in enumerate(parts, 1):
        if DETAIL.match(part):
            continue
        readable = CJK_SPACE.sub('', part)
        if BACKGROUND.search(readable) or NEGATED.search(readable):
            continue
        if re.fullmatch(r'[A-Z][a-z]+(?:[ -][A-Z][a-z]+){0,5}', readable) and not ACTION.search(readable):
            continue  # Short title-cased headings such as "Weekly Research Seminar".
        category = predict(readable)
        if category == 'N' and SUBMISSION_REQUEST.search(readable):
            category = 'S'
        kind = LABELS.get(category)
        if not kind:
            continue
        match = ACTION.search(readable)
        title = readable[match.start():] if match else readable
        title = re.split(r'\s+(?:by|on|at)\s+(?:\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))',
                         title, maxsplit=1, flags=re.I)[0]
        location = PLACE.search(readable)
        tasks.append({'line': index, 'kind': kind, 'title': title.rstrip('.!?'),
                      'place': (location[1] or location[2]) if location else ''})
    return json.dumps({'tasks': tasks}, ensure_ascii=False)


def smart_extract(text, generate=_generate):
    grouped, rest = grouped_notices(text)
    parts = clauses(rest)
    if not parts:
        return grouped
    return grouped + assemble_tasks(parts, generate(parts))
