from dataclasses import dataclass
import math
from statistics import median
import numpy as np

from ..settings import SPEC
from ..textile_features.service import Frame, build_frame
from .estimator import train_core, model_value


@dataclass(frozen=True)
class Model:
    frame: Frame
    estimator: object
    reference: float

    def raw(self, row):
        value = float(model_value(self.estimator, np.asarray([self.frame.apply(row)]), self.reference))
        if not math.isfinite(value):
            raise ValueError('模型返回了无效预测')
        if SPEC['kind'] == 'probability':
            return min(1.0, max(0.0, value))
        return max(0.0, value)


@dataclass(frozen=True)
class Prediction:
    value: float
    distance: float
    novelty: str | None
    vector: tuple[float, ...]


def fit(rows):
    rows = sorted(rows, key=lambda row: (row.observed, row.ticket))
    if len(rows) < 24:
        raise ValueError('已确认历史样本不足，至少需要 24 条训练证据')
    labels = [row.actual for row in rows if row.actual is not None]
    if len(labels) != len(rows):
        raise ValueError('训练样本须有已确认实绩')
    if SPEC['kind'] == 'probability' and len(set(labels)) < 2:
        raise ValueError('二元风险训练须同时包含正例和负例')
    frame = build_frame(rows)
    estimator = train_core(np.asarray([frame.apply(row) for row in rows]), np.asarray(labels))
    ref = sum(labels) / len(labels) if SPEC['kind'] == 'probability' else median(labels)
    return Model(frame, estimator, ref)


def predict(model, row):
    vector = model.frame.apply(row)
    distance = model.frame.distance(row)
    novelty = None
    if row.zone not in model.frame.zones:
        novelty = '新作业区域'
    elif distance > 4.5:
        novelty = '物性超出历史范围'
    return Prediction(round(model.raw(row), 6), round(distance, 4), novelty,
                      tuple(round(value, 5) for value in vector))
