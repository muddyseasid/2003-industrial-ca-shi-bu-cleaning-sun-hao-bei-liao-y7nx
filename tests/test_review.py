from dataclasses import replace
from datetime import timedelta
from rag_cycle.loss_backtest.service import assess, error_allowance, split_samples
from rag_cycle.settings import SPEC


def test_future_label_cannot_train(bench):
    # TRAP-42
    old = bench.split.train[0]
    changed = replace(old, verified=bench.cutoff - timedelta(days=1))
    result = split_samples((changed,), bench.cutoff)
    assert not result.train and result.purged == (changed,)


def test_empty_holdout_has_no_loss(bench):
    # TRAP-43
    report = assess(bench.model, replace(bench.split, audit=()))
    assert report['loss'] is None and report['zones'] == []


def test_shared_lot_is_purged(bench):
    past = bench.split.train[0]
    pair = replace(bench.split.audit[0], group=past.group)
    result = split_samples((past, pair), bench.cutoff)
    assert result.purged == (past,) and result.audit == (pair,)


def test_unknown_truth_is_not_a_zero(bench):
    result = split_samples((bench.split.pending[0],), bench.cutoff)
    assert result.pending == (bench.split.pending[0],)
    assert not result.audit


def test_small_audit_has_no_interval(bench):
    minimum = replace(bench.split, audit=bench.split.audit[:1])
    assert error_allowance(bench.model, minimum) == (None if SPEC['kind'] == 'estimate' else 0.0)


def test_partition_is_conservative(bench):
    sums = sum(len(value) for value in (bench.split.train, bench.split.audit, bench.split.pending, bench.split.purged))
    assert sums == len(bench.rows)
    assert bench.audit['audit'] == sum(zone['size'] for zone in bench.audit['zones'])


def test_detection_report_separates_misses_from_false_positives():
    from rag_cycle.loss_backtest.metrics import detection_report
    result = detection_report([(1,2),(1,.8),(0,2),(0,.9),(0,.7)],1)
    assert result['flagged'] == 2 and result['recall'] == .5 and result['precision'] == .5
    assert result['false_positive_rate'] == .333333
    assert detection_report([(0,.2)],1)['recall'] is None
