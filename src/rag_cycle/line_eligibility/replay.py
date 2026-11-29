"""按实绩确认顺序滚动回放，判定每条洗涤线是否仍可回归备料。

回放的每一步只使用当时已确认的实绩：训练证据按成熟间隔截断，误差统计也只
统计当前时点之前的评估单，避免任何未来信息泄漏。复核线不派出备料，但仍保留
监控预测以识别恢复时点。回放结论是不可变事件序列；晚到的实绩通过重跑生成新
的回放结论，旧结论另行留档可查。
"""
from dataclasses import dataclass, field
from datetime import timedelta
from math import ceil

from ..mass_regression.service import fit, predict
from . import policy


@dataclass(frozen=True)
class ZoneStatus:
    zone: str
    mode: str
    since: str | None
    matured: int
    short_events: int
    consecutive_short: int
    clean_streak: int
    donor: str | None
    transitions: tuple


@dataclass(frozen=True)
class ReplayEvent:
    ticket: str
    zone: str
    group: str
    verified: str
    mode: str
    donor: str | None
    prediction: float | None
    actual: float
    requested_packs: int | None
    actual_packs: int
    short_pack: bool
    held: bool
    abs_error: float | None
    reason: str


@dataclass
class _ZoneState:
    matured: list = field(default_factory=list)
    mode: str = policy.REVIEW
    since: object | None = None
    donor: str | None = None
    short_streak: int = 0
    clean_streak: int = 0
    short_events: int = 0
    transitions: list = field(default_factory=list)
    model_cache: dict = field(default_factory=dict)
    predictions: dict = field(default_factory=dict)


def packs(value):
    return int(ceil(value / policy.PACK_KG)) * int(policy.PACK_KG)


class Replay:
    """滚动回放器。输入为已过截点校验、含已确认实绩的记录。"""

    def __init__(self, rows, cutoff=None):
        self.cutoff = cutoff
        confirmed = sorted((row for row in rows if row.actual is not None and row.verified is not None),
                           key=lambda row: (row.verified, row.ticket))
        self.orders = confirmed
        self.zones = sorted({row.zone for row in rows})
        self.states = {zone: _ZoneState() for zone in self.zones}
        self.events = []
        for row in confirmed:
            self._step(row)

    # -- 只依赖时点之前证据的查询 -------------------------------------------------

    def _training_rows(self, zone, as_of):
        horizon = as_of - timedelta(days=policy.MATURITY_DAYS)
        return [row for row in self.states[zone].matured
                if row.verified < horizon and row.observed < horizon]

    def _own_model(self, zone, as_of):
        state = self.states[zone]
        train = self._training_rows(zone, as_of)
        if len(train) < policy.MIN_OWN_SAMPLES:
            return None, len(train)
        key = (as_of, len(train))
        if key not in state.model_cache:
            state.model_cache[key] = fit(train)
        return state.model_cache[key], len(train)

    def _error_quantile(self, zone, as_of):
        state = self.states[zone]
        values = sorted(abs(row.actual - state.predictions[row.ticket])
                        for row in state.matured
                        if state.predictions.get(row.ticket) is not None and row.verified < as_of)
        if len(values) < policy.MIN_ERROR_SAMPLES:
            return None, len(values)
        index = min(len(values) - 1, ceil(.9 * (len(values) + 1)) - 1)
        return values[index], len(values)

    def _choose_donor(self, zone, as_of):
        """借线排名：他线本线模型可拟合、资格非复核且有足够误差样本，按九十分位绝对误差升序。"""
        ranked = []
        for other in sorted(self.states):
            if other == zone or self.states[other].mode == policy.REVIEW:
                continue
            model, _n_train = self._own_model(other, as_of)
            if model is None:
                continue
            error, _n_scored = self._error_quantile(other, as_of)
            if error is None:
                continue
            ranked.append((round(error, 5), other, model))
        if not ranked:
            return None
        ranked.sort(key=lambda item: (item[0], item[1]))
        return ranked[0]

    # -- 单步回放 ---------------------------------------------------------------

    def _step(self, row):
        as_of = row.verified
        zone = row.zone
        state = self.states[zone]
        held_before = state.mode == policy.REVIEW

        own_model, n_train = self._own_model(zone, as_of)
        donor = donor_model = donor_error = None
        if own_model is not None:
            mode, model = policy.OWN_LINE, own_model
            source_reason = f'本线训练证据 {n_train} 条'
        else:
            choice = self._choose_donor(zone, as_of)
            if choice is None:
                mode, model = policy.REVIEW, None
                source_reason = f'本线证据 {n_train} 条不足且无健康可借洗涤线'
            else:
                donor_error, donor, donor_model = choice
                mode, model = policy.BORROWED, donor_model
                source_reason = (f'本线证据 {n_train} 条不足，借用{donor}'
                                 f'（九十分位绝对误差 {round(donor_error, 5)}）')

        if model is None:
            prediction = requested = abs_error = None
            short = False
        else:
            prediction = round(predict(model, row).value, 6)
            requested = packs(prediction)
            short = requested < packs(row.actual)
            abs_error = round(abs(row.actual - prediction), 6)
        actual_packs = packs(row.actual)

        reason = source_reason
        if held_before and model is not None:
            reason = '复核中仅监控，不派出备料；' + source_reason
        elif model is None:
            reason = source_reason

        self.events.append(ReplayEvent(
            row.ticket, zone, row.group, as_of.isoformat(), mode, donor,
            prediction, row.actual, requested, actual_packs, short,
            held_before if model is not None else True, abs_error, reason))
        state.predictions[row.ticket] = prediction
        state.matured.append(row)
        if model is not None:
            state.donor = donor if mode == policy.BORROWED else None
            self._transition(state, as_of, mode, short, own_model is not None, source_reason)

    def _transition(self, state, as_of, mode, short, own_available, source_reason):
        if short:
            state.short_streak += 1
            state.clean_streak = 0
            state.short_events += 1
        else:
            state.clean_streak += 1
            state.short_streak = 0

        if state.mode in (policy.OWN_LINE, policy.BORROWED):
            if state.short_streak >= policy.CONSECUTIVE_SHORT_LIMIT:
                state.mode = policy.REVIEW
                state.since = as_of
                state.transitions.append({'at': as_of.isoformat(), 'to': policy.REVIEW,
                                          'reason': '连续少备整包达到 %d 单，转复核' % policy.CONSECUTIVE_SHORT_LIMIT,
                                          'mode_at_fault': mode, 'donor': state.donor})
            elif mode == policy.OWN_LINE and state.mode == policy.BORROWED:
                state.mode = policy.OWN_LINE
                state.since = as_of
                state.donor = None
                state.transitions.append({'at': as_of.isoformat(), 'to': policy.OWN_LINE,
                                          'reason': '本线证据成熟，切换回本线回归备料'})
            return

        # 当前为复核：先看恢复，再看首次启用。
        if own_available and state.clean_streak >= policy.RECOVERY_CLEAN_ORDERS:
            state.mode = policy.OWN_LINE
            state.since = as_of
            state.donor = None
            state.short_streak = 0
            state.transitions.append({'at': as_of.isoformat(), 'to': policy.OWN_LINE,
                                      'reason': '连续 %d 单监控无少备整包，恢复本线备料' % policy.RECOVERY_CLEAN_ORDERS})
        elif state.since is None and not short:
            state.mode = mode
            state.since = as_of
            state.transitions.append({'at': as_of.isoformat(), 'to': mode, 'reason': source_reason})

    # -- 输出 -------------------------------------------------------------------

    def status(self, zone):
        state = self.states[zone]
        return ZoneStatus(zone, state.mode,
                          None if state.since is None else state.since.isoformat(),
                          len(state.matured), state.short_events, state.short_streak,
                          state.clean_streak, state.donor, tuple(state.transitions))

    def zone_statuses(self):
        return [self.status(zone) for zone in self.zones]

    def current_mode(self, zone):
        """回放截点下某条线的当前资格；从未出现实绩的线按复核处理。"""
        state = self.states.get(zone)
        if state is None or not state.matured:
            return policy.REVIEW, None
        return state.mode, state.donor

    def model_for(self, zone, as_of=None):
        """按回放口径给出某条线在指定时点的本线模型，证据不足返回 None。"""
        model, _ = self._own_model(zone, self.cutoff if as_of is None else as_of)
        return model

    def zone_events(self, zone):
        return tuple(event for event in self.events if event.zone == zone)

    def as_dicts(self):
        return [event.__dict__.copy() for event in self.events]
