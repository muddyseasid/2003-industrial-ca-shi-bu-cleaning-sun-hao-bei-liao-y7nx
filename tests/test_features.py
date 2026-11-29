from dataclasses import replace
import math
import pytest
from rag_cycle.textile_features.service import build_frame, project, robust_span, describe
from rag_cycle.settings import SPEC


def test_changed_readings_are_reflected(bench):
    # TRAP-54
    row = bench.split.pending[0]
    low = SPEC['ranges'][0][0]
    changed = replace(row, readings=(low, *row.readings[1:]))
    assert bench.model.frame.apply(row)[0] != bench.model.frame.apply(changed)[0]


def test_repeat_projections_are_exact(bench):
    row = bench.split.pending[0]
    assert project(row) == project(row)
    assert len(project(row)) == 6
    assert all(math.isfinite(value) for value in project(row))


def test_constant_features_keep_positive_scale():
    assert robust_span([.4] * 30) == .06


def test_unknown_zone_is_zero_encoded(bench):
    frame = bench.model.frame
    row = replace(bench.split.pending[0], zone='未开通')
    assert not any(frame.apply(row)[len(frame.centers):])


def test_clear_schema_order(bench):
    details = describe(bench.model.frame)
    assert details['feature_labels'][:4] == SPEC['features']
    assert len(details['features']) == 6


def test_fit_only_uses_supplied_training_rows(bench):
    rows = bench.split.train
    assert build_frame(rows) == build_frame(tuple(reversed(rows)))
    with pytest.raises(ValueError, match='无可用'):
        build_frame([])
