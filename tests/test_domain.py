from dataclasses import replace
from rag_cycle.settings import SPEC
from rag_cycle.stock_issues.allocation import choose
from rag_cycle.stock_issues.business import evaluate
from rag_cycle.stock_issues.service import Candidate


def candidate(ticket, group, score, units=1, route='普通', held=None, raw=(0,0,0,0), zone=None):
    return Candidate(ticket, group, zone or SPEC['zones'][0], .5, raw, score, units, route, held, None)


def test_field_rule_with_known_readings(bench):
    record = bench.split.pending[0]
    assert evaluate(replace(record,readings=(45,.1,2,110)),(.24,.4,.3,.4),12,11,0)[1] == 15


def test_domain_allocation_with_exact_expected_tasks():
    rows = [candidate('a','g',4,units=10),candidate('b','g',3,units=10),candidate('c','h',2,units=10)]
    assert choose(rows, 40) == {'a':10,'c':10}
    assert choose(list(reversed(rows)), 40) == {'a':10,'c':10}
