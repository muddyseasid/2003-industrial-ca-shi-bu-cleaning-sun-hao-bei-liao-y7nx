from dataclasses import dataclass, replace
from collections import defaultdict

from ..settings import SPEC
from ..mass_regression.service import predict
from ..line_eligibility.policy import BORROWED, OWN_LINE, REVIEW
from .allocation import choose, group


@dataclass(frozen=True)
class Candidate:
    ticket: str
    group: str
    zone: str
    value: float
    raw: tuple[float, ...]
    score: float
    requested: int
    route: str
    held: str | None
    novelty: str | None
    line_mode: str = OWN_LINE
    donor: str | None = None

    @property
    def eligible(self):
        return not self.held and self.requested > 0


def wanted(row, result, limit, slack, line_mode=OWN_LINE, donor=None, held_reason=None):
    from .business import evaluate
    normalized = tuple((value - low) / (high - low)
                       for value, (low, high) in zip(row.readings, SPEC['ranges']))
    score, requested, route, held = evaluate(row, normalized, result.value, limit, slack or 0)
    if result.novelty and not held:
        held = result.novelty
    if held_reason:
        held = f'{held}；{held_reason}' if held else held_reason
        requested = 0
    return Candidate(row.ticket, row.group, row.zone, result.value, row.readings,
                     round(score, 6), int(requested), route, held, result.novelty,
                     line_mode, donor)


def assemble(rows, model, capacity, limit, slack, eligibility=None):
    """eligibility: ticket -> (line_mode, donor, donor_model|None)。

    复核线的待处理单转复核、不派出备料；借用线用捐赠线模型出预测；本线与默认
    情形沿用全局模型。
    """
    def resolve(row):
        if eligibility is None:
            return OWN_LINE, None, model, None
        line_mode, donor, donor_model = eligibility.get(row.ticket, (OWN_LINE, None, None))
        if line_mode == REVIEW:
            return line_mode, donor, model, '洗涤线回归备料复核，暂不派出整包'
        if line_mode == BORROWED:
            if donor_model is None:
                return REVIEW, donor, model, '借用洗涤线模型不可用，转复核暂不派出整包'
            return line_mode, donor, donor_model, None
        return line_mode, donor, model, None

    candidates = []
    for row in rows:
        line_mode, donor, active_model, held_reason = resolve(row)
        result = predict(active_model, row)
        candidates.append(wanted(row, result, limit, slack, line_mode, donor, held_reason))
    notes = {}
    if SPEC['code'] in {'2007', '2009'}:
        grouped = group(candidates, 'group')
        for row in candidates:
            members = grouped[row.group]
            if len(members) != 2 or any(member.held for member in members):
                notes[row.ticket] = '同组证据不完整或仍有异常'
        candidates = [replace(row, held=row.held or notes.get(row.ticket)) for row in candidates]
    decision = choose(candidates, capacity)
    if isinstance(decision, tuple):
        approved, notes = decision
    else:
        approved = decision
    overhead = 2 * len({row.group for row in candidates if approved.get(row.ticket)}) if SPEC['code'] == '2013' else 0
    if any(qty < 0 for qty in approved.values()) or sum(approved.values()) + overhead > capacity:
        raise RuntimeError('计划超出本班额度')
    output = []
    for row in sorted(candidates, key=lambda item: (-item.score, item.ticket)):
        qty = approved.get(row.ticket, 0)
        if qty and (not row.eligible or qty > row.requested):
            raise RuntimeError('业务规则发出了无效资源')
        status = '已分流' if notes.get(row.ticket) and not row.held and not qty else '复核' if row.held else ('已安排' if qty else ('等候' if row.requested else '观察'))
        reason = row.held or notes.get(row.ticket) or (row.route if qty else ('能力不足或组合约束未满足' if row.requested else '当前无需调度'))
        output.append({'ticket': row.ticket, 'zone': row.zone, 'group': row.group, 'status': status,
                       'prediction': row.value, 'score': row.score, 'requested': row.requested,
                       'units': qty, 'reason': reason, 'readings': list(row.raw), 'route': row.route,
                       'line_mode': row.line_mode, 'donor': row.donor})
    return output
