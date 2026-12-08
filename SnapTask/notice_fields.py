"""Conservative parsing of explicit dates, clocks, and notice labels."""
from datetime import date
import re
import unicodedata

MONTHS = {word.lower(): i for i, word in enumerate(
    'January February March April May June July August September October November December'.split(), 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
YMD = re.compile(r'(?<!\d)(20\d{2})\s*[年./-]\s*(\d{1,2})\s*[月./-]\s*(\d{1,2})(?:日|号|號)?(?!\d)')
SLASH = re.compile(r'(?<![\d/])(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d{2})(?![\d/])')
MONTH_TEXT = re.compile(r'\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d{2})\b', re.I)
WEEK_ZH = re.compile(r'^\s*[(]?\s*(?:星期|禮拜|礼拜|周|週)\s*([一二三四五六日天])')
WEEK_EN = re.compile(r'^\s*[(]\s*(Mon(?:day)?|Tue(?:sday)?|Wed(?:nesday)?|Thu(?:rsday)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)\b', re.I)
ZONE = re.compile(r'\b(?:(?:UTC|GMT)(?:[+-]\d{1,2}(?::\d{2})?)?|HKT|CST|EST|EDT|PST|PDT)\b|香港時間|香港时间|北京時間|北京时间', re.I)
FIELD = re.compile(
    r'^\s*(?:(?P<date>日期|date)|(?P<time>時間|时间|時段|时段|time|event time)|'
    r'(?P<place>地點|地点|場地|场地|地點地址|會場|会场|教室|venue|place|location|room))\s*:\s*(?P<value>.+)$', re.I)

PART = r'凌晨|早上|上午|中午|下午|晚上'
ZI = r'零〇一二兩两三四五六七八九十\d'
HAN_CLOCK = re.compile(
    rf'(?P<part>{PART})?\s*(?P<h>[{ZI}]{{1,3}})\s*(?:點(?:鐘)?|点(?:钟)?|時|时)(?!間|间|段|候|區|区)'
    rf'\s*(?:(?P<half>半)|(?P<minute>[{ZI}]{{1,3}})\s*分)?')
COLON_CLOCK = re.compile(
    rf'(?<![\d:])(?P<part>{PART})?\s*(?P<h>\d{{1,2}})\s*:\s*(?P<m>\d{{2}})(?!\d)\s*(?P<marker>[ap]\.?m\.?)?', re.I)
EN_HOUR = re.compile(r'(?<![\d:/.-])(?P<h>\d{1,2})\s*(?P<marker>[ap]\.?m\.?)(?!\w)', re.I)
RANGE = re.compile(r'\s*(?:至|到|[-–—~～]|\bto\b)\s*', re.I)
HAN_SPACE = re.compile(r'(?<=[\u3400-\u9fff])[^\S\r\n]+(?=[\u3400-\u9fff])')
HAN_DIGIT = dict(zip('零〇一二兩两三四五六七八九', (0, 0, 1, 2, 2, 2, 3, 4, 5, 6, 7, 8, 9)))


def clean_line(text):
    s = HAN_SPACE.sub('', unicodedata.normalize('NFKC', text)).strip()
    return re.sub(r'(?<=\d)[ \t]+(?=\d{1,2}\s*[年月日号號])', '', s)


def _date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def date_values(text):
    text = clean_line(text)
    values = {_date(*map(int, m.groups())) for m in YMD.finditer(text)}
    for m in MONTH_TEXT.finditer(text):
        if month := MONTHS.get(m[1].lower()):
            values.add(_date(int(m[3]), month, int(m[2])))
    for m in SLASH.finditer(text):
        first, second, year = map(int, m.groups())
        candidates = {_date(year, first, second), _date(year, second, first)} - {None}
        tail = text[m.end():].split('\n', 1)[0]
        weekday = WEEK_ZH.match(tail)
        english = WEEK_EN.match(tail)
        if weekday or english:
            idx = ('一二三四五六日天'.index(weekday[1]) if weekday
                   else ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun').index(english[1][:3].lower()))
            candidates = {d for d in candidates if d.weekday() == min(idx, 6)}
        values.update(candidates)
    return {value.isoformat() for value in values if value}


def exact_date(text):
    values = date_values(text)
    return next(iter(values)) if len(values) == 1 else ''


def date_like(text):
    return bool(YMD.search(text) or MONTH_TEXT.search(text) or SLASH.search(text))


def zone_values(text):
    return {m[0].upper().replace('時間', '时间') for m in ZONE.finditer(text)}


def time_zone(text):
    zones = zone_values(text)
    return next(iter(zones)) if len(zones) == 1 else ''


def _han_number(text):
    if text.isdecimal():
        return int(text)
    if '十' in text:
        high, _, low = text.partition('十')
        if (high and high not in HAN_DIGIT) or (low and low not in HAN_DIGIT):
            return -1
        return HAN_DIGIT.get(high, 1) * 10 + HAN_DIGIT.get(low, 0)
    if text and all(n in HAN_DIGIT for n in text):
        return int(''.join(str(HAN_DIGIT[n]) for n in text))
    return -1


def _clock(hour, minute, period):
    if not (0 <= minute < 60 and 0 <= hour < 24):
        return ''
    if period:
        if not 1 <= hour <= 12:
            return ''
        if period in ('下午', '晚上', 'pm'):
            hour = hour % 12 + 12
        elif period == '中午':
            if hour not in (11, 12, 1):
                return ''
            hour = 13 if hour == 1 else hour
        else:
            hour %= 12
    return f'{hour:02}:{minute:02}'


def clock_tokens(text):
    s = ZONE.sub('', clean_line(text))
    hits = []
    for pattern in (COLON_CLOCK, EN_HOUR, HAN_CLOCK):
        for m in pattern.finditer(s):
            if any(a < m.end() and m.start() < b for a, b, _ in hits):
                continue
            g = m.groupdict()
            marker = g.get('marker') or ''
            part = g.get('part')
            if pattern == HAN_CLOCK and not part and _han_number(g['h']) < 13:
                # Without a period marker, a bare Chinese hour can be ambiguous.
                continue
            minute = 30 if g.get('half') else _han_number(g.get('m') or g.get('minute') or '0')
            value = _clock(_han_number(g['h']), minute, part or marker.lower().replace('.', ''))
            if value:
                hits.append((m.start(), m.end(), value))
    return s, sorted(hits)


def exact_time(text):
    _, hits = clock_tokens(text)
    return hits[0][2] if hits else ''


def event_clock(text):
    """Return start and end only for a single explicit clock or a same-day labelled range."""
    s, hits = clock_tokens(text)
    values = {hit[2] for hit in hits}
    if len(values) == 1:
        if len(hits) == 1 and re.search(r'(?:至|到|[-–—~～]|\bto\b)\s*\S', s[hits[0][1]:], re.I):
            return '', ''  # An incomplete endpoint should not look like a confirmed range.
        return hits[0][2], ''
    if len(hits) == 2:
        first, second = hits
        if RANGE.fullmatch(s[first[1]:second[0]]) and first[2] < second[2]:
            return first[2], second[2]
    return '', ''


def field(line):
    if m := FIELD.match(line):
        return next((k, m['value']) for k in ('date', 'time', 'place') if m[k])
    if re.match(r'^\s*[:|.]?\s*\d', line) and date_like(line):
        # A date-only row, or one whose OCR dropped the "Date" label.
        return 'date', line
    return None
