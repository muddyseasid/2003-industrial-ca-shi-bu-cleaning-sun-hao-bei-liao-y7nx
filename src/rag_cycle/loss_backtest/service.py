from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from math import ceil
from statistics import median

from ..settings import SPEC
from ..mass_regression.service import predict
from .metrics import estimate_loss, calibration_bands, detection_report


@dataclass(frozen=True)
class Split:
    train: tuple
    audit: tuple
    pending: tuple
    purged: tuple


def split_samples(rows, cutoff):
    """Training labels must have matured before the holdout period starts."""
    horizon = cutoff - timedelta(days=8)
    train, audit, pending, purged = [], [], [], []
    for row in rows:
        if row.actual is None:
            pending.append(row)
        elif row.observed >= horizon:
            audit.append(row)
        elif row.verified < horizon:
            train.append(row)
        else:
            purged.append(row)
    audit_groups = {row.group for row in audit}
    # Lot effects must not cross the calendar boundary.
    clean_train = []
    for row in train:
        if row.group in audit_groups:
            purged.append(row)
        else:
            clean_train.append(row)
    return Split(tuple(clean_train), tuple(audit), tuple(pending), tuple(purged))


def assess(model, split):
    scored = defaultdict(list)
    all_rows = []
    for row in split.audit:
        value = predict(model, row).value
        pair = (row.actual, value)
        scored[row.zone].append(pair)
        all_rows.append(pair)
    bands = calibration_bands(all_rows)
    fallback = [(actual, model.reference) for actual, _ in all_rows]
    return {'training': len(split.train), 'audit': len(split.audit), 'purged': len(split.purged),
            'pending': len(split.pending), 'loss': estimate_loss(all_rows),
            'reference_loss': estimate_loss(fallback), 'bands': bands,
            'detection': detection_report(all_rows, SPEC['limit']) if SPEC['kind'] == 'novelty' else None,
            'zones': [{'zone': zone, 'size': len(items), 'loss': estimate_loss(items)}
                      for zone, items in sorted(scored.items())]}


def error_allowance(model, split):
    if SPEC['kind'] != 'estimate':
        return 0.0
    values = sorted(abs(row.actual - predict(model, row).value) for row in split.audit)
    if len(values) < 8:
        return None
    return round(values[min(len(values) - 1, ceil(.9 * (len(values) + 1)) - 1)], 5)
