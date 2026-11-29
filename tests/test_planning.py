from copy import deepcopy
import pytest
from rag_cycle.stock_issues.service import assemble


def test_zero_capacity_cannot_allocate(bench):
    # TRAP-24
    plan, _ = bench.preview(capacity=0)
    assert plan['allocated'] == 0 and not any(row['units'] for row in plan['rows'])


def test_capacity_never_overdraws(bench):
    for capacity in (0, 1, 7, 40, 60):
        plan, _ = bench.preview(capacity=capacity)
        assert sum(row['units'] for row in plan['rows']) == plan['allocated']
        assert plan['allocated'] + plan['overhead'] == plan['resource_use'] <= capacity
        assert all(0 <= row['units'] <= row['requested'] for row in plan['rows'])


def test_novelty_is_held(bench):
    plan, _ = bench.preview()
    row = next(row for row in plan['rows'] if row['zone'] == '首次启用区域')
    assert row['status'] == '复核' and row['units'] == 0


def test_reordered_input_keeps_plan(bench):
    plan, _ = bench.preview()
    reverse = assemble(reversed(bench.split.pending), bench.model, plan['capacity'], plan['limit'],
                       bench.slack, eligibility=bench.eligibility)
    assert reverse == plan['rows']


def test_negative_capacity_is_rejected(bench):
    with pytest.raises(ValueError, match='作业额度'):
        bench.preview(capacity=-1)


def test_pending_items_are_exhaustively_partitioned(bench):
    plan, fingerprint = bench.preview()
    assert {row['ticket'] for row in plan['rows']} == {row.ticket for row in bench.split.pending}
    assert len(fingerprint) == 64
