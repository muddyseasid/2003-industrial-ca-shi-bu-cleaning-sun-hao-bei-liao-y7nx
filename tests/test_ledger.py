from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import pytest
from rag_cycle.laundry_intake.service import signature
from rag_cycle.return_register.records import Missing, Stale, WriteConflict, export_plan
from rag_cycle.return_register.service import Register


@pytest.fixture
def archive(tmp_path):
    return Register(tmp_path / 'test.sqlite3')


def candidate(bench):
    result, _ = bench.preview()
    result = deepcopy(result)
    result['rows'][0]['units'] = 1
    return result, signature(result)


def test_duplicate_issue_keeps_first_receipt(archive, bench):
    # TRAP-26
    plan, key = candidate(bench)
    first, saved = archive.commit(plan, key, None, '交班甲')
    again, duplicate = archive.commit(plan, key, None, '交班乙')
    assert saved and not duplicate
    assert again == first and again.operator == '交班甲'


def test_stale_write_leaves_previous_issue(archive, bench):
    plan, key = candidate(bench)
    archive.commit(plan, key, None, '第一班')
    next_plan = dict(plan, capacity=400)
    with pytest.raises(Stale):
        archive.commit(next_plan, signature(next_plan), None, '第二班')
    assert archive.head().fingerprint == key


def test_concurrent_same_preview_is_single_write(archive, bench):
    plan, key = candidate(bench)
    with ThreadPoolExecutor(max_workers=3) as threads:
        results = list(threads.map(lambda n: archive.commit(plan, key, None, str(n)), range(3)))
    assert sum(saved for _, saved in results) == 1
    assert len(archive.history()) == 1


def test_mismatched_fingerprint_fails(archive, bench):
    plan, _ = candidate(bench)
    with pytest.raises(WriteConflict, match='已改动'):
        archive.commit(plan, 'invalid', None, '交接员')


def test_reopened_archive_keeps_plan(archive, bench):
    plan, key = candidate(bench)
    archive.commit(plan, key, None, '交接员')
    assert Register(archive.path).lookup(key).plan == plan
    with pytest.raises(Missing):
        archive.lookup('missing')


def test_exported_ticket_is_not_formula(bench):
    plan, _ = candidate(bench)
    plan['rows'][0]['ticket'] = '=2+2'
    assert "'=2+2" in export_plan(plan)
