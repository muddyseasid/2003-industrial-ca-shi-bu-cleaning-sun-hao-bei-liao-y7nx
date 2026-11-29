from collections import Counter
from copy import deepcopy
from dataclasses import replace
import pytest
from rag_cycle.stock_issues.compare import compare
from rag_cycle.mass_regression.explain import local_probe, training_identity
from rag_cycle.settings import SPEC


def test_zero_budget_has_exactly_the_negated_default_change(bench):
    normal, _ = bench.preview()
    zero, _ = bench.preview(capacity=0)
    report = compare(normal, zero)
    assert report['delta_units'] == -normal['allocated']
    assert report['delta_overhead'] == -normal['overhead']
    assert report['resource_after'] == 0
    for zone, summary in report['by_zone'].items():
        assert summary['removed'] == sum(row['units'] for row in normal['rows'] if row['zone'] == zone)
    assert len({item['ticket'] for item in report['changes']}) == len(report['changes'])


def test_identical_plan_comparison_is_empty(bench):
    normal, _ = bench.preview()
    report = compare(normal, deepcopy(normal))
    assert report['by_zone'] == {} and report['changes'] == []
    assert report['resource_before'] == report['resource_after']


def test_source_boundary_is_enforced(bench):
    normal, _ = bench.preview()
    altered = dict(normal, source_hash='different')
    with pytest.raises(ValueError, match='同一批'):
        compare(normal, altered)


def test_signed_plan_training_hash_covers_revision(bench):
    rows = bench.split.train
    original = training_identity(rows)
    assert original == training_identity(tuple(reversed(rows)))
    amended = replace(rows[0], revision=rows[0].revision + 1)
    assert training_identity((amended, *rows[1:])) != original


def test_local_probe_preserves_record(bench):
    record = bench.split.pending[0]
    saved = tuple(record.readings)
    items = local_probe(bench.model, record)
    assert len(items) == len(SPEC['features'])
    assert set(row['feature'] for row in items) == set(SPEC['features'])
    assert record.readings == saved
    for item in items:
        left, right = item['probes']
        assert left['reading'] - 1e-5 <= item['measured'] <= right['reading'] + 1e-5
        assert item['spread'] == max(abs(left['change']), abs(right['change']))


def test_report_distinguishes_quarantine_from_capacity(bench):
    empty_plan, _ = bench.preview(capacity=0)
    normal, _ = bench.preview()
    stages = Counter(row['status'] for row in empty_plan['rows'])
    assert stages['复核'] > 0
    assert stages['复核'] == sum(row['status'] == '复核' for row in normal['rows'])
    result = compare(normal, empty_plan)
    assert all(item['before'] != '复核' for item in result['changes'])


def test_mature_labels_leave_pending_queue_without_retraining(bench):
    from rag_cycle.laundry_intake.service import snapshot
    from rag_cycle.loss_backtest.service import split_samples
    payload = deepcopy(bench.payload)
    index = next(index for index, row in enumerate(payload['tickets'])
                 if row['ticket'] == bench.split.pending[0].ticket and row['actual'] is None)
    source = payload['tickets'][index]
    source['actual'] = 1
    source['verified'] = bench.cutoff.isoformat()
    selected, _ = snapshot(payload['tickets'], bench.cutoff)
    updated = split_samples(selected, bench.cutoff)
    assert training_identity(updated.train) == training_identity(bench.split.train)
    assert source['ticket'] not in {row.ticket for row in updated.pending}
    assert source['ticket'] in {row.ticket for row in updated.audit}


def test_comparison_credits_removed_rows_when_source_is_same(bench):
    plan, _ = bench.preview()
    item = next(row for row in plan['rows'] if row['units'])
    subset = dict(plan, rows=[row for row in plan['rows'] if row['ticket'] != item['ticket']],
                  allocated=plan['allocated']-item['units'])
    result = compare(plan, subset)
    removed = next(row for row in result['changes'] if row['ticket'] == item['ticket'])
    assert removed['after'] == '撤出' and removed['delta'] == -item['units']
