import csv
from io import StringIO
import pytest
from fastapi.testclient import TestClient
from rag_cycle.webapi import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('APP_STATE', str(tmp_path))
    return TestClient(app)


def test_runtime_routes(client):
    assert client.get('/healthz').json()['trained'] > 24
    assert client.get('/api/profile').json()['excluded']
    assert client.get('/api/model/audit').json()['audit'] > 8


def test_export_preserves_ticket_set(client):
    result = client.get('/api/plan').json()['plan']['rows']
    rows = csv.DictReader(StringIO(client.get('/api/export').text))
    assert {line['单号'] for line in rows} == {row['ticket'] for row in result}


def test_evidence_is_traceable(client):
    row = client.get('/api/plan').json()['plan']['rows'][0]
    detail = client.get('/api/tickets/'+row['ticket']).json()
    assert list(detail['measurements'].values()) == row['readings']
    assert client.get('/api/tickets/not-here').status_code == 404


def test_default_work_can_be_issued(client):
    preview = client.get('/api/plan').json()
    assert preview['plan']['allocated'] > 0
    response = client.post('/api/plan/issue', json={'fingerprint':preview['fingerprint'],'operator':'验收员'})
    assert response.status_code == 200, response.text
    assert response.json()['receipt']['evidence']['source_hash'] == preview['plan']['source_hash']
    assert client.get('/api/receipts').json()['items'][0]['fingerprint'] == preview['fingerprint']


def test_invalid_capacity_returns_business_error(client):
    assert client.get('/api/plan?capacity=-1').status_code == 422


def test_line_panel_and_replay_endpoints(client):
    panel = client.get('/api/lines').json()['lines']
    assert {item['zone'] for item in panel}
    assert all(item['mode'] in ('本线', '借用', '复核') for item in panel)
    replay = client.get('/api/replay').json()
    assert replay['events'] and all('short_pack' in event for event in replay['events'])
    scoped = client.get('/api/replay', params={'zone': panel[0]['zone']}).json()
    assert all(event['zone'] == panel[0]['zone'] for event in scoped['events'])


def test_replay_archive_keeps_runs_queryable(client):
    first = client.post('/api/replay/archive').json()
    assert first['archived'] is True
    # 同证据重跑回读同一 run。
    again = client.post('/api/replay/archive').json()
    assert again['archived'] is False and again['run_id'] == first['run_id']
    detail = client.get('/api/replay/runs/' + first['run_id'])
    assert detail.status_code == 200 and detail.json()['run_id'] == first['run_id']
    listing = client.get('/api/replay/runs').json()['items']
    assert [item['run_id'] for item in listing] == [first['run_id']]
    assert client.get('/api/replay/runs/missing').status_code == 404


def test_preview_rows_carry_line_mode(client):
    rows = client.get('/api/plan').json()['plan']['rows']
    assert all(row['line_mode'] in ('本线', '借用', '复核') for row in rows)
    assert 'line_eligibility' in client.get('/api/plan').json()['plan']


def test_hold_does_not_become_receipt(client):
    zero = client.get('/api/plan?capacity=0').json()
    response = client.post('/api/plan/issue',json={'capacity':0,'fingerprint':zero['fingerprint'],'operator':'验收员'})
    assert response.status_code == 409
    assert not client.get('/api/receipts').json()['items']
