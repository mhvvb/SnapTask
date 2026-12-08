"""SnapTask's sparse, bilingual linear action classifier; standard library only."""
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import unicodedata

CLASSES = ('N', 'R', 'S', 'A', 'T')
MODEL_PATH = Path(__file__).with_name('assets') / 'action_model.json'
CJK_SPACE = re.compile(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])')
# Normalize these common notice words for scoring only; source evidence keeps its script.
CJK_EQUIVALENTS = str.maketrans(dict(zip(
    '請報參與應須時週學補課繳遞發佈圖館會確認攜帶證準備領讀處記複轉臺資訊講師錄選曆書問閉簽組討論',
    '请报参与应须时周学补课缴递发布图馆会确认携带证准备领读处记复转台资讯讲师录选历书问闭签组讨论')))


def features(line):
    text = CJK_SPACE.sub('', unicodedata.normalize('NFKC', line).casefold()).translate(CJK_EQUIVALENTS)
    text = re.sub(r'\d+', '0', text)
    words = re.findall(r"[a-z]+(?:'[a-z]+)?|0|[\u3400-\u9fff]+", text)
    result = set()
    for i, word in enumerate(words):
        if word.isascii():
            result.add('w:' + word)
            if i and words[i-1].isascii():
                result.add('p:' + words[i-1] + ' ' + word)
            if i <= 3:
                result.add('h:' + word)
            # Character fragments transfer inflections, e.g. register / registering.
            if len(word) >= 4:
                bordered = '^' + word + '$'
                result.update('e:' + bordered[j:j+4] for j in range(len(bordered)-3))
        else:
            for n in (2, 3):
                result.update('z:' + word[j:j+n] for j in range(len(word)-n+1))
    return result


def probabilities(scores):
    peak = max(scores)
    scaled = [math.exp(s - peak) for s in scores]
    total = sum(scaled)
    return [s / total for s in scaled]


@lru_cache(maxsize=1)
def load_model():
    data = json.loads(MODEL_PATH.read_text(encoding='utf-8'))
    if tuple(data['classes']) != CLASSES or data['version'] != 1:
        raise ValueError('Unexpected task classifier format.')
    return data['weights']


def predict(line):
    weights = load_model()
    active = sorted(features(line) & weights.keys())
    if not active:
        return 'N'
    scores = [0.0] * len(CLASSES)
    for feature in active:
        for i, value in enumerate(weights[feature]):
            scores[i] += value / 100
    distribution = probabilities(scores)
    best = max(range(len(CLASSES)), key=distribution.__getitem__)
    return CLASSES[best] if distribution[best] >= 0.54 else 'N'
