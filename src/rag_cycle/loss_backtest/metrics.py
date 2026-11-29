from statistics import mean
from ..settings import SPEC


def estimate_loss(pairs):
    if not pairs or SPEC['kind'] == 'novelty':
        return None
    if SPEC['kind'] == 'probability':
        return round(mean((actual - value) ** 2 for actual, value in pairs), 7)
    if SPEC.get('quantile'):
        q = SPEC['quantile']
        return round(mean(max(q * (actual - value), (1 - q) * (value - actual))
                          for actual, value in pairs), 5)
    return round(mean(abs(actual - value) for actual, value in pairs), 5)


def calibration_bands(pairs):
    if not pairs or SPEC['kind'] == 'novelty':
        return []
    ceiling = 1.0 if SPEC['kind'] == 'probability' else max(value for _, value in pairs)
    width = max(.000001, ceiling / 5)
    bands = [[] for _ in range(5)]
    for actual, prediction in pairs:
        bands[min(4, int(prediction / width))].append((actual, prediction))
    return [{'from': round(i * width, 4), 'to': round((i + 1) * width, 4),
             'count': len(rows), 'observed': round(mean(actual for actual, _ in rows), 5) if rows else None,
             'predicted': round(mean(value for _, value in rows), 5) if rows else None}
            for i, rows in enumerate(bands)]


def detection_report(pairs, cutoff):
    if not pairs:
        return {'flagged': 0, 'precision': None, 'recall': None, 'false_positive_rate': None}
    tagged = sum(actual > 0 for actual, _ in pairs)
    flags = sum(value >= cutoff for _, value in pairs)
    correct = sum(actual > 0 and value >= cutoff for actual, value in pairs)
    normal = len(pairs) - tagged
    return {'flagged': flags, 'cutoff': cutoff,
            'precision': round(correct / flags, 6) if flags else None,
            'recall': round(correct / tagged, 6) if tagged else None,
            'false_positive_rate': round((flags - correct) / normal, 6) if normal else None}
