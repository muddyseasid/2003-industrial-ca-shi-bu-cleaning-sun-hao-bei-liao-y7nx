from dataclasses import replace
from hashlib import sha256

from ..settings import SPEC


def local_probe(model, record):
    """Change one measured quantity at a time. Interactions are re-evaluated in the projected vector."""
    current = model.raw(record)
    results = []
    for index, (label, span) in enumerate(zip(SPEC['features'], SPEC['ranges'])):
        lower, upper = span
        value = record.readings[index]
        step = (upper - lower) * .05
        probes = []
        for trial in (max(lower, value - step), min(upper, value + step)):
            vector = list(record.readings)
            vector[index] = trial
            changed = replace(record, readings=tuple(vector))
            probes.append({'reading': round(trial, 5), 'change': round(model.raw(changed) - current, 6)})
        results.append({'feature': label, 'measured': value, 'probes': probes,
                        'spread': max(abs(probe['change']) for probe in probes)})
    return sorted(results, key=lambda row: (-row['spread'], SPEC['features'].index(row['feature'])))


def training_identity(rows):
    digest = sha256()
    for row in sorted(rows, key=lambda item: item.ticket):
        digest.update(repr((row.ticket, row.revision, row.verified.isoformat(), row.readings, row.actual)).encode('utf-8'))
        digest.update(b'\n')
    return digest.hexdigest()
