from dataclasses import replace
import math
import pytest
from rag_cycle.mass_regression.service import fit, predict
from rag_cycle.settings import SPEC


def test_new_zone_is_distinct(bench):
    # TRAP-44
    row = replace(bench.split.pending[0], zone='支援区域')
    result = predict(bench.model, row)
    assert result.novelty == '新作业区域'


def test_prediction_is_independent(bench):
    # TRAP-53
    rows = bench.split.pending
    expected = {row.ticket: predict(bench.model, row) for row in rows}
    assert {row.ticket: predict(bench.model, row) for row in reversed(rows)} == expected


def test_too_few_labeled_samples_fail(bench):
    with pytest.raises(ValueError, match='至少需要'):
        fit(bench.split.train[:8])


def test_unconfirmed_samples_do_not_train(bench):
    with pytest.raises(ValueError, match='已确认实绩'):
        fit(bench.split.train[:30] + (bench.split.pending[0],))


def test_scores_have_valid_shape(bench):
    result = predict(bench.model, bench.split.pending[0])
    assert result.value >= 0 and result.distance >= 0
    assert len(result.vector) == 6 + len(bench.model.frame.zones)
    if SPEC['kind'] == 'probability':
        assert result.value <= 1


def test_training_order_reproducibility(bench):
    rebuilt = fit(tuple(reversed(bench.split.train)))
    assert math.isclose(rebuilt.raw(bench.split.pending[0]), bench.model.raw(bench.split.pending[0]), abs_tol=1e-7)
