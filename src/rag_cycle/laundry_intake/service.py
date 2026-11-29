from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import math

from ..settings import SPEC


def instant(value):
    if not isinstance(value, str):
        raise ValueError('时间必须包含时区')
    point = datetime.fromisoformat(value)
    if point.tzinfo is None:
        raise ValueError('时间必须包含时区')
    return point.astimezone(timezone.utc)


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('读数必须为有限数值')
    return float(value)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def signature(value):
    return sha256(canonical(value).encode()).hexdigest()


from .contracts import Record


def required_text(source, key):
    value = source[key]
    if not isinstance(value, str) or not value.strip() or len(value) > 60:
        raise ValueError(f'{key} 必须为 1–60 个字符')
    return value.strip()


def decode(source):
    if not isinstance(source, dict):
        raise ValueError('记录必须是对象')
    observed = instant(source['observed'])
    received = instant(source['received'])
    if received < observed:
        raise ValueError('收单时间早于观测时间')
    values = source['readings']
    if not isinstance(values, list) or len(values) != len(SPEC['features']):
        raise ValueError('读数维度不匹配')
    readings = tuple(finite(item) for item in values)
    for value, (low, high) in zip(readings, SPEC['ranges']):
        if not low <= value <= high:
            raise ValueError('现场读数超出设备量程')
    actual = source.get('actual')
    verified = source.get('verified')
    if (actual is None) != (verified is None):
        raise ValueError('实绩与实绩确认时间应成对送达')
    if verified is not None:
        verified = instant(verified)
        actual = finite(actual)
        if verified < received or actual < 0:
            raise ValueError('实绩时间或数值无效')
        if SPEC['kind'] == 'probability' and actual not in (0, 1):
            raise ValueError('风险结果必须为二元标签')
    zone = required_text(source, 'zone')
    revision = source['revision']
    if type(revision) is not int or revision < 1:
        raise ValueError('修订号必须为正整数')
    return Record(required_text(source, 'ticket'), required_text(source, 'group'), zone,
                  observed, received, readings, actual, verified, revision)


def snapshot(rows, cutoff):
    """A conflicting final revision quarantines the ticket. A later receipt cannot hide the earlier version."""
    candidates = defaultdict(list)
    diagnostics = []
    for line, payload in enumerate(rows, start=1):
        try:
            row = decode(payload)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            diagnostics.append({'line': line, 'reason': '无效证据', 'detail': str(exc)})
            continue
        if row.received > cutoff:
            diagnostics.append({'ticket': row.ticket, 'reason': '收单晚于截点'})
            continue
        if row.verified and row.verified > cutoff:
            row = Record(row.ticket, row.group, row.zone, row.observed, row.received,
                         row.readings, None, None, row.revision)
        candidates[row.ticket].append(row)
    selected = []
    for ticket, revisions in sorted(candidates.items()):
        latest = max(row.revision for row in revisions)
        distinct = {row for row in revisions if row.revision == latest}
        if len(distinct) != 1:
            diagnostics.append({'ticket': ticket, 'reason': '同修订号证据冲突'})
            continue
        selected.append(distinct.pop())
    return selected, diagnostics


def read_fixture():
    location = Path(__file__).resolve().parents[3] / 'sample_data' / 'shift.json'
    return json.loads(location.read_text(encoding='utf-8'))
