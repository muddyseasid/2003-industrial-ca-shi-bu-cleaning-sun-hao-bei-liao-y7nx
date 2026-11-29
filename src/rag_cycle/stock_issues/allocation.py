from collections import defaultdict
from itertools import chain
from math import ceil


def order(rows):
    return sorted((row for row in rows if row.eligible), key=lambda row: (-row.score, row.ticket))


def group(rows, attr):
    grouped = defaultdict(list)
    for row in rows:
        grouped[getattr(row, attr)].append(row)
    return grouped


def allocate(rows, cap, partial=False):
    selected = {}
    for row in rows:
        units = min(row.requested, cap) if partial else row.requested
        if 0 < units <= cap:
            selected[row.ticket] = units
            cap -= units
    return selected


def atomic_sets(sets, cap, overhead=0):
    selected = {}
    for members in sets:
        cost = sum(row.requested for row in members) + overhead
        if members and cost <= cap and all(row.eligible for row in members):
            selected.update((row.ticket, row.requested) for row in members)
            cap -= cost
    return selected


def distinct_first(rows, key):
    groups = group(rows, key)
    return list(chain.from_iterable(sorted((members[i] for members in groups.values() if len(members) > i),
                                           key=lambda row: (-row.score, row.ticket))
                                    for i in range(max(map(len, groups.values()), default=0))))


def choose(rows, cap):
    result = {}
    for batches in group(order(rows), 'group').values():
        remaining = min(int(cap * .45), cap - sum(result.values()))
        result.update(allocate(batches, remaining))
    return result
