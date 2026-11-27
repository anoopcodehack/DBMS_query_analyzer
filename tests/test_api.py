"""
Tests for all Flask REST API endpoints.
"""
import json
import pytest
from app import app

@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

def test_index_route(client):
    response = client.get('/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "QueryMetrics" in html
    assert "Database Query Performance Analyzer" in html

def test_api_status(client):
    response = client.get('/api/status')
    assert response.status_code == 200
    data = response.get_json()
    assert "engine" in data
    assert data["engine"] in ["SQLITE", "MYSQL"]
    assert "records_count" in data
    assert data["records_count"] > 0
    assert "total_queries" in data
    assert data["total_queries"] >= 5
    assert isinstance(data["active_indexes"], list)

def test_api_catalog(client):
    response = client.get('/api/catalog')
    assert response.status_code == 200
    catalog = response.get_json()
    assert isinstance(catalog, list)
    assert len(catalog) >= 5
    
    first = catalog[0]
    assert "query_id" in first
    assert "query_name" in first
    assert "query_sql" in first
    assert "description" in first

def test_api_benchmark_success(client):
    payload = {
        "query_id": 1,
        "test_label": "UNIT_TEST_SINGLE",
        "repetitions": 2
    }
    response = client.post('/api/benchmark', json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["query_id"] == 1
    assert data["repetitions"] == 2
    assert "average_elapsed_ms" in data
    assert data["average_elapsed_ms"] >= 0
    assert len(data["all_runs"]) == 2
    assert "plan" in data["latest_result"]

def test_api_benchmark_validation_errors(client):
    # Missing query_id
    r1 = client.post('/api/benchmark', json={})
    assert r1.status_code == 400
    
    # Non-integer query_id
    r2 = client.post('/api/benchmark', json={"query_id": "not_an_id"})
    assert r2.status_code == 400
    
    # Non-existent query_id
    r3 = client.post('/api/benchmark', json={"query_id": 999999})
    assert r3.status_code == 404

def test_api_benchmark_compare(client):
    payload = {"query_id": 1}
    response = client.post('/api/benchmark/compare', json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["query_id"] == 1
    assert "baseline" in data
    assert "optimized" in data
    assert "explanation" in data
    assert "speedup_pct" in data["explanation"]
    assert "access_transition" in data["explanation"]
    assert data["baseline"]["elapsed_ms"] >= 0
    assert data["optimized"]["elapsed_ms"] >= 0

def test_api_benchmark_compare_invalid_id(client):
    r = client.post('/api/benchmark/compare', json={"query_id": 999999})
    assert r.status_code == 404

def test_api_indexes_toggle(client):
    # 1. Create index
    r_create = client.post('/api/indexes/toggle', json={
        "index_name": "idx_demo_records_status",
        "action": "CREATE"
    })
    assert r_create.status_code == 200
    d_create = r_create.get_json()
    assert d_create["success"] is True
    assert "created" in d_create["message"].lower() or "already exists" in d_create["message"].lower()

    # Verify status reflects it
    r_stat = client.get('/api/status')
    active_idx = [idx["name"] for idx in r_stat.get_json().get("active_indexes", [])]
    assert "idx_demo_records_status" in active_idx

    # 2. Drop index
    r_drop = client.post('/api/indexes/toggle', json={
        "index_name": "idx_demo_records_status",
        "action": "DROP"
    })
    assert r_drop.status_code == 200
    d_drop = r_drop.get_json()
    assert d_drop["success"] is True

    # 3. Invalid index name rejected
    r_inv = client.post('/api/indexes/toggle', json={
        "index_name": "malicious_or_unknown_index",
        "action": "CREATE"
    })
    assert r_inv.status_code == 400

def test_api_history(client):
    # Ensure at least one run exists
    client.post('/api/benchmark', json={"query_id": 1, "test_label": "HIST_TEST"})
    
    response = client.get('/api/history/1')
    assert response.status_code == 200
    history = response.get_json()
    assert isinstance(history, list)
    assert len(history) > 0
    
    entry = history[0]
    assert "query_id" in entry
    assert "elapsed_ms" in entry
    assert "test_label" in entry

def test_api_view_summary(client):
    response = client.get('/api/view/summary')
    assert response.status_code == 200
    summary = response.get_json()
    assert isinstance(summary, list)
    if len(summary) > 0:
        entry = summary[0]
        assert "query_id" in entry
        assert "elapsed_ms" in entry
        assert "status" in entry

def test_api_audit(client):
    # Benchmark run automatically triggers audit
    client.post('/api/benchmark', json={"query_id": 1, "test_label": "AUDIT_VERIFY"})
    
    response = client.get('/api/audit')
    assert response.status_code == 200
    logs = response.get_json()
    assert isinstance(logs, list)
    assert len(logs) > 0
    
    latest = logs[0]
    assert "audit_id" in latest
    assert "result_id" in latest
    assert "event_type" in latest
    assert latest["event_type"] == "RESULT_INSERTED"
    assert "details" in latest

def test_api_seed(client):
    response = client.post('/api/seed', json={"count": 1000})
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert "Successfully seeded" in data["message"]

def test_api_reconnect_invalid_config(client):
    # Connecting to invalid host/port should return 400 error cleanly without 500 crash
    response = client.post('/api/reconnect', json={
        "host": "127.0.0.1",
        "port": 9999,
        "database": "non_existent_db",
        "user": "root",
        "password": "wrong_password"
    })
    assert response.status_code == 400
    data = response.get_json()
    assert data["success"] is False
    assert "error" in data
