"""
Unit and Integration Tests for Custom SQL Workbench & Dynamic Index Optimization
"""

import pytest
import json
from app import app, init_sqlite_db

@pytest.fixture
def client():
    app.config['TESTING'] = True
    init_sqlite_db()
    with app.test_client() as client:
        yield client

def test_custom_benchmark_valid_query(client):
    """Verifies that a valid SELECT query benchmarks and returns execution plan and suggestions."""
    payload = {
        "query_sql": "SELECT record_id, category, amount, status FROM DemoRecords WHERE status = 'ACTIVE' LIMIT 20",
        "iterations": 2
    }
    response = client.post('/api/benchmark/custom', 
                           data=json.dumps(payload), 
                           content_type='application/json')
    assert response.status_code == 200
    data = response.get_json()
    assert data['success'] is True
    assert 'avg_elapsed_ms' in data
    assert 'rows_returned' in data
    assert 'plan' in data
    assert 'suggestions' in data
    assert isinstance(data['preview_rows'], list)

def test_custom_benchmark_security_blocks_drop(client):
    """Verifies that malicious or destructive SQL queries are blocked with 400 error."""
    payload = {
        "query_sql": "DROP TABLE DemoRecords;",
        "iterations": 1
    }
    response = client.post('/api/benchmark/custom', 
                           data=json.dumps(payload), 
                           content_type='application/json')
    assert response.status_code == 400
    data = response.get_json()
    assert data['success'] is False
    assert "Security Restriction" in data['error']

def test_custom_benchmark_security_blocks_update(client):
    """Verifies that UPDATE queries are blocked."""
    payload = {
        "query_sql": "UPDATE DemoRecords SET status = 'CANCELLED' WHERE record_id = 1",
        "iterations": 1
    }
    response = client.post('/api/benchmark/custom', 
                           data=json.dumps(payload), 
                           content_type='application/json')
    assert response.status_code == 400
    data = response.get_json()
    assert data['success'] is False

def test_custom_index_create_and_drop(client):
    """Verifies that custom index creation and dropping works seamlessly."""
    # 1. Create Index
    create_payload = {
        "index_name": "idx_test_custom_amount",
        "table_name": "DemoRecords",
        "columns": "(amount)",
        "action": "CREATE"
    }
    res_create = client.post('/api/custom/create_index',
                             data=json.dumps(create_payload),
                             content_type='application/json')
    assert res_create.status_code == 200
    data_create = res_create.get_json()
    assert data_create['success'] is True

    # 2. Drop Index
    drop_payload = {
        "index_name": "idx_test_custom_amount",
        "table_name": "DemoRecords",
        "action": "DROP"
    }
    res_drop = client.post('/api/custom/create_index',
                           data=json.dumps(drop_payload),
                           content_type='application/json')
    assert res_drop.status_code == 200
    data_drop = res_drop.get_json()
    assert data_drop['success'] is True
