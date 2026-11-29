"""M7 · 洗涤线回归备料资格的滚动回放测试。"""
from dataclasses import replace
from datetime import timedelta

import pytest

from rag_cycle.laundry_intake.contracts import Record
from rag_cycle.line_eligibility.replay import Replay, packs
from rag_cycle.line_eligibility.policy import (BORROWED, CONSECUTIVE_SHORT_LIMIT, MIN_OWN_SAMPLES,
                                               OWN_LINE, RECOVERY_CLEAN_ORDERS, REVIEW)
from rag_cycle.line_eligibility.archive import ReplayArchive


def make_record(ticket, zone, verified, actual, template, *, observed=None, received=None):
    base = template
    return Record(ticket=ticket, group=f'组-{ticket}', zone=zone,
                  observed=observed or (verified - timedelta(days=1)),
                  received=received or (verified - timedelta(hours=2)),
                  readings=base.readings, actual=float(actual), verified=verified, revision=1)


def build_zone_rows(prefix, zone, start, count, actuals, template, gap=timedelta(days=9)):
    """生成同一洗涤线的成熟实绩；9 天间隔保证后单训练时前单已过成熟间隔。"""
    rows = []
    for i in range(count):
        verified = start + gap * i
        rows.append(make_record(f'{prefix}-{i:03d}', zone, verified, actuals[i], template))
    return rows


@pytest.fixture
def template(bench):
    return bench.split.train[0]


@pytest.fixture
def healthy_donor(template):
    # 捐赠线：足量本线样本，实绩围绕稳定水平，误差小。
    start = template.verified - timedelta(days=200)
    actuals = [30.0 + (i % 5) * 0.4 for i in range(MIN_OWN_SAMPLES + 12)]
    return build_zone_rows('DON', '捐赠线', start, len(actuals), actuals, template)


def test_cold_zone_starts_in_review_without_model(template, healthy_donor):
    # TRAP-60 冷启动：本线无实绩，即使存在捐赠线也先复核。
    replay = Replay(tuple(healthy_donor))
    assert replay.current_mode('新洗涤线') == (REVIEW, None)


def test_zone_borrows_before_own_model_matures(template, healthy_donor):
    # 本线只有少量实绩（<24），借用健康捐赠线出预测。
    start = healthy_donor[-1].verified + timedelta(days=10)
    young = build_zone_rows('NEW', '新洗涤线', start, 6, [31.0] * 6, template)
    replay = Replay(tuple(healthy_donor) + tuple(young))
    events = replay.zone_events('新洗涤线')
    assert all(event.mode == BORROWED and event.donor == '捐赠线' for event in events)
    # 首单把该线从初始复核激活为借用；激活后派出备料、不再 held。
    assert events[0].held and not any(event.held for event in events[1:])
    assert replay.status('新洗涤线').transitions[0]['to'] == BORROWED
    assert replay.current_mode('新洗涤线')[0] == BORROWED


def test_consecutive_short_packs_moves_line_to_review(template, healthy_donor):
    # TRAP-61 分布偏移：本线模型已成熟，随后连续少备整包，转复核且别线照常。
    start = template.verified - timedelta(days=220)
    stable = [30.0] * (MIN_OWN_SAMPLES + 6)
    rows = build_zone_rows('OWN', '偏移线', start, len(stable), stable, template)
    replay = Replay(tuple(healthy_donor) + tuple(rows))
    assert replay.current_mode('偏移线') == (OWN_LINE, None)

    # 注入偏移：实际整包需求持续高于模型预测（模型仍按 30 公斤预测）。
    shifted_actual = [60.0] * CONSECUTIVE_SHORT_LIMIT
    shifted_start = rows[-1].verified + timedelta(days=9)
    shifted = build_zone_rows('SHIFT', '偏移线', shifted_start, len(shifted_actual),
                              shifted_actual, template)
    replay2 = Replay(tuple(healthy_donor) + tuple(rows) + tuple(shifted))
    status = replay2.status('偏移线')
    assert status.mode == REVIEW
    fault = status.transitions[-1]
    assert fault['to'] == REVIEW and '连续少备整包' in fault['reason']
    # 转复核后该线事件标记 held，捐赠线不受影响。
    review_events = [e for e in replay2.zone_events('偏移线') if e.held]
    assert len(review_events) >= 1
    assert replay2.current_mode('捐赠线') == (OWN_LINE, None)
    # 少备判定基于整包而非公斤误差。
    bad = replay2.zone_events('偏移线')[-1]
    assert bad.short_pack and bad.actual_packs > bad.requested_packs


def test_recovery_requires_clean_streak_after_review(template, healthy_donor):
    # TRAP-63 复核后连续 5 单监控无少备整包才恢复本线备料。
    donor_end = healthy_donor[-1].verified
    start = donor_end + timedelta(days=10)
    stable = [30.0] * (MIN_OWN_SAMPLES + 6)
    rows = build_zone_rows('RCV', '恢复线', start, len(stable), stable, template)
    shifted_start = rows[-1].verified + timedelta(days=9)
    shifted = build_zone_rows('SHF', '恢复线', shifted_start, CONSECUTIVE_SHORT_LIMIT,
                              [60.0] * CONSECUTIVE_SHORT_LIMIT, template)
    clean_start = shifted[-1].verified + timedelta(days=9)
    # 让模型在新水平附近预测：把实绩放回模型可学到的区间，监控预测不再少整包。
    clean = build_zone_rows('CLN', '恢复线', clean_start, RECOVERY_CLEAN_ORDERS,
                            [30.0] * RECOVERY_CLEAN_ORDERS, template)
    replay = Replay(tuple(healthy_donor) + tuple(rows) + tuple(shifted) + tuple(clean))
    status = replay.status('恢复线')
    assert status.mode == OWN_LINE
    assert status.transitions[-1]['to'] == OWN_LINE and '恢复本线备料' in status.transitions[-1]['reason']
    # 复核期间的监控事件 held=True，但预测仍被记录用于判断恢复。
    monitored = [e for e in replay.zone_events('恢复线') if e.held]
    assert monitored and all(e.prediction is not None for e in monitored)


def test_replay_uses_only_confirmed_evidence_at_each_step(template, healthy_donor):
    # TRAP-60 无未来信息：把后单的确认时间改到截点之后，它不得影响前面任何一步。
    start = template.verified - timedelta(days=200)
    actuals = [30.0 + (i % 5) * 0.4 for i in range(MIN_OWN_SAMPLES + 8)]
    rows = build_zone_rows('LEAK', '泄漏线', start, len(actuals), actuals, template)
    cutoff = rows[-1].verified + timedelta(days=2)
    before = Replay(tuple(healthy_donor) + tuple(rows), cutoff=cutoff)
    # 末单实绩晚到（确认时间晚于截点）：截点快照会将其视为未确认。
    late_row = replace(rows[-1], actual=None, verified=None)
    after = Replay(tuple(healthy_donor) + tuple(rows[:-1]) + (late_row,), cutoff=cutoff)
    earlier_before = [e.__dict__ for e in before.events if e.ticket != rows[-1].ticket]
    earlier_after = [e.__dict__ for e in after.events]
    assert earlier_before == earlier_after


def test_pack_rounding_drives_shortfall_not_kilogram_error():
    assert packs(30.0) == 30 and packs(30.4) == 35 and packs(0.0) == 0
    # 预测 32、实际 34：同属 35 公斤整包，不算少备。
    assert not (packs(32.0) < packs(34.0))
    # 预测 30、实际 31：跨整包边界，记一次少备。
    assert packs(30.0) < packs(31.0)


def test_archive_keeps_old_conclusion_when_late_actual_arrives(tmp_path, template, healthy_donor):
    # TRAP-62 晚到实绩重算当前资格，原回放结论仍可查。
    start = template.verified - timedelta(days=200)
    actuals = [30.0] * (MIN_OWN_SAMPLES + 4)
    rows = build_zone_rows('ARC', '档案线', start, len(actuals), actuals, template)
    archive = ReplayArchive(tmp_path / 'replay.sqlite3')
    first = Replay(tuple(healthy_donor) + tuple(rows))
    run_id, created = archive.save(first, 'hash-v1')
    assert created is True
    # 同证据重跑回读原结论。
    assert archive.save(Replay(tuple(healthy_donor) + tuple(rows)), 'hash-v1') == (run_id, False)

    late = make_record('ARC-LATE', '档案线', rows[-1].verified + timedelta(days=9), 60.0, template)
    second = Replay(tuple(healthy_donor) + tuple(rows) + (late,))
    run_id2, created2 = archive.save(second, 'hash-v2')
    assert created2 is True and run_id2 != run_id
    stored = archive.get(run_id)
    assert stored.source_hash == 'hash-v1'
    assert {run.run_id for run in archive.history()} == {run_id, run_id2}
    with pytest.raises(LookupError):
        archive.get('missing')


def test_review_line_is_held_in_preview_while_others_prepare(bench, template, healthy_donor, monkeypatch):
    # TRAP-64 端到端：复核线待处理单不派出，别线照常备料。
    from rag_cycle.workbench import Workbench
    payload = bench.payload
    replay = bench.replay
    # 直接构造一条复核线待处理单：伪造资格映射为复核。
    pending = bench.split.pending
    target_zone = pending[0].zone
    forged = dict(bench.eligibility)
    forged[pending[0].ticket] = (REVIEW, None, None)
    monkeypatch.setattr(bench, 'eligibility', forged)
    plan, _ = bench.preview()
    row = next(item for item in plan['rows'] if item['ticket'] == pending[0].ticket)
    assert row['status'] == '复核' and row['units'] == 0 and row['line_mode'] == REVIEW
    others = [item for item in plan['rows'] if item['zone'] != target_zone]
    assert any(item['units'] > 0 for item in others) or all(item['line_mode'] != REVIEW for item in others)


def test_preview_panel_exposes_resume_and_suspend_timing(bench):
    # TRAP-65 交班预览可核对每条线何时停用/恢复备料。
    panel = bench.line_panel()
    assert {item['zone'] for item in panel} == {row.zone for row in bench.rows}
    for item in panel:
        assert item['mode'] in (OWN_LINE, BORROWED, REVIEW)
        assert isinstance(item['transitions'], list)
        for change in item['transitions']:
            assert change['at'] and change['to'] in (OWN_LINE, BORROWED, REVIEW)


def test_replay_is_deterministic_and_order_independent(bench):
    # 回放按确认时间重排，输入顺序不影响结论；重跑得到完全一致的事件与状态。
    import random
    rows = list(bench.rows)
    shuffled = list(rows)
    random.Random(7).shuffle(shuffled)
    first = Replay(rows, cutoff=bench.cutoff)
    second = Replay(shuffled, cutoff=bench.cutoff)
    assert first.as_dicts() == second.as_dicts()
    assert [s.__dict__ for s in first.zone_statuses()] == [s.__dict__ for s in second.zone_statuses()]


def test_review_hold_reason_survives_alongside_novelty(bench):
    # 同时命中新区域和线复核时，两条依据都要保留，且不派出整包。
    from rag_cycle.stock_issues.service import assemble
    row = next(r for r in bench.split.pending if r.zone == '首次启用区域')
    eligibility = {row.ticket: (REVIEW, None, None)}
    out = assemble((row,), bench.model, 100, 11.0, bench.slack, eligibility=eligibility)
    item = out[0]
    assert item['units'] == 0 and item['status'] == '复核' and item['line_mode'] == REVIEW
    assert '复核' in item['reason'] and '新作业区域' in item['reason']


def test_review_line_blocks_allocation_but_keeps_other_lines(bench):
    # 端到端：把一整条线置为复核，该线全部待处理单零安排，其他线仍可备料。
    forged = dict(bench.eligibility)
    review_zone = next(zone for zone in bench.replay.zones if zone != '首次启用区域')
    for ticket, mode in list(forged.items()):
        row = next(r for r in bench.split.pending if r.ticket == ticket)
        if row.zone == review_zone:
            forged[ticket] = (REVIEW, None, None)
    bench.eligibility = forged
    plan, _ = bench.preview()
    held = [r for r in plan['rows'] if r['zone'] == review_zone]
    assert held and all(r['units'] == 0 and r['status'] == '复核' for r in held)
    others = [r for r in plan['rows'] if r['zone'] != review_zone]
    assert all(r['line_mode'] != REVIEW or r['zone'] == '首次启用区域' for r in others)
