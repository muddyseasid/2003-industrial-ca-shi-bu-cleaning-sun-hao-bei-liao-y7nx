from collections import Counter, defaultdict
from dataclasses import dataclass

from ..settings import SPEC


@dataclass(frozen=True)
class Change:
    ticket: str
    group: str
    zone: str
    before: str
    after: str
    earlier_units: int
    current_units: int
    reason: str

    @property
    def delta(self):
        return self.current_units - self.earlier_units


def changes_between(old, new):
    """Surface changes in assignment, including a lost group member and changes in route."""
    before = {row['ticket']: row for row in old['rows']}
    after = {row['ticket']: row for row in new['rows']}
    for key in sorted(before.keys() | after.keys()):
        first, second = before.get(key), after.get(key)
        if first and second and all(first[name] == second[name] for name in ('units', 'status', 'reason')):
            continue
        visible = second or first
        yield Change(key, visible['group'], visible['zone'],
                     first['status'] if first else '新到', second['status'] if second else '撤出',
                     first['units'] if first else 0, second['units'] if second else 0,
                     second['reason'] if second else '不在新批交班证据内')


def compare(old, new):
    if old['source_hash'] != new['source_hash']:
        raise ValueError('预案比较需要使用同一批原始证据')
    changes = list(changes_between(old, new))
    by_zone = defaultdict(lambda: Counter(added=0, removed=0, moved=0))
    items = []
    for item in changes:
        counters = by_zone[item.zone]
        counters['added'] += max(0, item.delta)
        counters['removed'] += max(0, -item.delta)
        counters['moved'] += int(item.before != item.after)
        items.append({'ticket': item.ticket, 'group': item.group, 'zone': item.zone,
                      'before': item.before, 'after': item.after, 'reason': item.reason, 'delta': item.delta})
    diff = new['allocated'] - old['allocated']
    if sum(item['delta'] for item in items) != diff:
        raise ValueError('预案比较资源差额不守恒')
    return {'object': SPEC['ticket'], 'delta_units': diff,
            'delta_overhead': new['overhead'] - old['overhead'],
            'resource_before': old['resource_use'], 'resource_after': new['resource_use'],
            'changes': items, 'by_zone': dict(sorted(by_zone.items()))}
