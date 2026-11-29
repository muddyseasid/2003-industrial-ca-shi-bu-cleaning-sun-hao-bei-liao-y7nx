from datetime import timedelta
import pytest
from rag_cycle.laundry_intake import service


def test_conflicting_latest_is_quarantined(sample, bench):
    # TRAP-20
    second = dict(sample, group='不一致来源')
    rows, diagnostics = service.snapshot([sample, second], bench.cutoff)
    assert not rows
    assert diagnostics[0]['reason'] == '同修订号证据冲突'


def test_identical_rows_collapse(sample, bench):
    rows, diagnostics = service.snapshot([sample, sample], bench.cutoff)
    assert len(rows) == 1
    assert not diagnostics


def test_late_revision_does_not_hide_received(sample, bench):
    late = dict(sample, revision=2, received=(bench.cutoff + timedelta(minutes=1)).isoformat())
    rows, diagnostics = service.snapshot([late, sample], bench.cutoff)
    assert rows[0].revision == 1
    assert diagnostics[0]['reason'] == '收单晚于截点'


def test_explicit_revision_replaces_previous(sample, bench):
    rows, _ = service.snapshot([dict(sample, revision=3), sample], bench.cutoff)
    assert rows[0].revision == 3


def test_partially_received_truth_must_be_quarantined(sample, bench):
    rows, diagnostics = service.snapshot([dict(sample, actual=1, verified=None)], bench.cutoff)
    assert rows == [] and '成对' in diagnostics[0]['detail']


@pytest.mark.parametrize('value', [True, float('nan'), float('inf'), '2.4'])
def test_nonphysical_values_are_rejected(sample, value):
    sample['readings'][0] = value
    with pytest.raises(ValueError):
        service.decode(sample)


def test_utc_roundtrip():
    assert service.instant('2026-11-29T08:00:00+08:00') == service.instant('2026-11-29T00:00:00Z')
