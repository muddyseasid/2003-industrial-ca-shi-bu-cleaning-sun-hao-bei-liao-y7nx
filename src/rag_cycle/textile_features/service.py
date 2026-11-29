from dataclasses import dataclass
from math import isfinite
from statistics import median

from ..settings import SPEC
from ..laundry_intake.contracts import Record
from .relations import derived


@dataclass(frozen=True)
class Frame:
    centers: tuple[float, ...]
    scales: tuple[float, ...]
    zones: tuple[str, ...]

    def apply(self, row: Record):
        raw = project(row)
        standardized = tuple((value - center) / scale
                             for value, center, scale in zip(raw, self.centers, self.scales))
        return standardized + tuple(float(row.zone == zone) for zone in self.zones)

    def distance(self, row: Record):
        values = self.apply(row)[:len(self.centers)]
        return max(map(abs, values))


def project(row):
    raw = tuple((feature - low) / (high - low)
                for feature, (low, high) in zip(row.readings, SPEC['ranges']))
    extension = tuple(derived(raw))
    if not extension or not all(map(isfinite, extension)):
        raise ValueError('派生特征不可用')
    return raw + extension


def robust_span(values):
    ordered = sorted(values)
    lower = ordered[(len(ordered) - 1) // 4]
    upper = ordered[(len(ordered) - 1) * 3 // 4]
    return max(.06, upper - lower)


def build_frame(rows):
    if not rows:
        raise ValueError('训练特征无可用记录')
    features = tuple(zip(*(project(row) for row in rows)))
    return Frame(tuple(median(column) for column in features),
                 tuple(robust_span(column) for column in features),
                 tuple(sorted({row.zone for row in rows})))


def describe(frame):
    return {'feature_labels': [*SPEC['features'], *SPEC['derived']],
            'normalization': '仅训练集拟合的中位数和四分位距',
            'zones': list(frame.zones), 'features': [
                {'center': round(center, 5), 'span': round(span, 5)}
                for center, span in zip(frame.centers, frame.scales)]}
