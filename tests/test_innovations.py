"""
Tests for Novel DBA Innovations:
1. Index Write-Penalty & Cost-Benefit Tradeoff Calculator
2. 1-Click Export Benchmark Audit Report
3. SQL Anti-Pattern Linter & Auto-Rewriter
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

def test_index_tradeoff_calculation(client):
    """Verifies that index cost-benefit tradeoff metrics are computed correctly."""
    payload = {
        "index_name": "idx_demo_records_status",
        "index_columns": "(status)",
        "speedup_pct": 75.5,
        "records_count": 100000
    }
    res = client.post('/api/benchmark/tradeoff', 
                      data=json.dumps(payload), 
                      content_type='application/json')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] is True
    tr = data['tradeoff']
    assert tr['read_speedup_pct'] == 75.5
    assert tr['write_penalty_pct'] > 0
    assert tr['storage_mb'] > 0
    assert tr['recommendation_level'] == 'STRONGLY_FAVORABLE'
    assert 'verdict' in tr

def test_export_audit_report(client):
    """Verifies that the full system audit report is compiled cleanly with schema verification."""
    res = client.get('/api/report/export')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] is True
    rep = data['report']
    assert 'title' in rep
    assert 'generated_at' in rep
    assert 'active_engine' in rep
    assert 'schema_integrity' in rep
    assert rep['schema_integrity']['normalization'] == 'Third Normal Form (3NF)'
    assert rep['schema_integrity']['tables_count'] == 8
    assert isinstance(rep['catalog_summary'], list)
    assert isinstance(rep['recent_benchmarks'], list)
    assert isinstance(rep['recent_audit_events'], list)

def test_sql_linter_clean_query(client):
    """Verifies that a well-formed query passes the linter with zero anti-patterns."""
    payload = {
        "query_sql": "SELECT record_id, category, amount FROM DemoRecords WHERE status = 'ACTIVE' LIMIT 20;"
    }
    res = client.post('/api/sql/lint', 
                      data=json.dumps(payload), 
                      content_type='application/json')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] is True
    assert data['is_clean'] is True
    assert data['issues_count'] == 0

def test_sql_linter_detects_and_refactors_anti_patterns(client):
    """Verifies that leading wildcard and non-sargable functions are detected and refactored."""
    bad_sql = "SELECT * FROM DemoRecords WHERE customer_name LIKE '%Sharma' AND YEAR(created_at) = 2025"
    res = client.post('/api/sql/lint', 
                      data=json.dumps({"query_sql": bad_sql}), 
                      content_type='application/json')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] is True
    assert data['is_clean'] is False
    assert data['issues_count'] >= 2
    
    issue_codes = [iss['code'] for iss in data['issues']]
    assert 'LEADING_WILDCARD' in issue_codes
    assert 'FUNCTION_ON_COLUMN' in issue_codes
    
    # Verify refactored query
    refactored = data['refactored_sql']
    assert "LIKE 'Sharma%'" in refactored
    assert "created_at >= '2025-01-01'" in refactored
    assert "LIMIT 50" in refactored
