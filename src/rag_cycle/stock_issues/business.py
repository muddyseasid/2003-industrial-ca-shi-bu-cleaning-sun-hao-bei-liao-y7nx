from math import ceil, floor
from ..settings import SPEC


def evaluate(row, signals, y, limit, slack):
    a, b, c, d = signals
    pack = 5
    quantity = ceil(y / pack) * pack
    if quantity > row.readings[0]:
        return y, quantity, '人工称重', '整包超过实际重量'
    if c > .82 and d < .35:
        return y, quantity, '复核纤维损耗', '薄料重复翻洗'
    return y, quantity if y >= limit else 0, '增加整包返还备料', None
