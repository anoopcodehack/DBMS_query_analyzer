"""
Tests for database initialization, schema integrity, triggers, and views.
"""
import os
import sqlite3
import pytest
from app import init_sqlite_db, SQLITE_PATH

@pytest.fixture(scope="module")
def db_conn():
    """Initializes and provides an SQLite connection."""
    init_sqlite_db()
    conn = sqlite3.connect(SQLITE_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    yield conn
    conn.close()

def test_sqlite_file_exists():
    assert os.path.exists(SQLITE_PATH), f"SQLite database file not found at {SQLITE_PATH}"

def test_required_tables_exist(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row[0] for row in cursor.fetchall()}
    
    expected_tables = {
        'Users',
        'QueryCatalog',
        'BenchmarkRuns',
        'BenchmarkResults',
        'IndexExperiments',
        'OptimizationSuggestions',
        'BenchmarkAudit',
        'DemoRecords'
    }
    for expected in expected_tables:
        assert expected in tables, f"Expected table '{expected}' not found in database"

def test_view_benchmark_summary_exists(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='view' AND name='BenchmarkSummary';")
    view = cursor.fetchone()
    assert view is not None, "View 'BenchmarkSummary' does not exist in database"
    
    # Query the view to ensure syntax and joined tables are valid
    cursor.execute("SELECT * FROM BenchmarkSummary LIMIT 5;")
    # Should not raise any OperationalError
    rows = cursor.fetchall()
    assert isinstance(rows, list)

def test_audit_trigger_fires_on_result_insert(db_conn):
    cursor = db_conn.cursor()
    
    # 1. Insert a test run
    cursor.execute(
        "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (?, ?, ?, ?)",
        (1, 1, 'TEST_RUN', 'Pytest trigger verification')
    )
    db_conn.commit()
    test_run_id = cursor.lastrowid
    assert test_run_id > 0
    
    # 2. Insert into BenchmarkResults
    test_label = "TRIGGER_VERIFICATION_UNIT_TEST"
    cursor.execute(
        "INSERT INTO BenchmarkResults (run_id, test_label, elapsed_ms, rows_returned, plan_summary) VALUES (?, ?, ?, ?, ?)",
        (test_run_id, test_label, 12.345, 100, '{"note": "test"}')
    )
    db_conn.commit()
    result_id = cursor.lastrowid
    assert result_id > 0
    
    # 3. Verify Trigger 'trg_benchmark_result_audit' automatically inserted into BenchmarkAudit
    cursor.execute("SELECT audit_id, result_id, event_type, details FROM BenchmarkAudit WHERE result_id = ?", (result_id,))
    audit_row = cursor.fetchone()
    assert audit_row is not None, "Trigger trg_benchmark_result_audit did NOT fire on BenchmarkResults insert!"
    assert audit_row[1] == result_id
    assert audit_row[2] == 'RESULT_INSERTED'
    assert test_label in audit_row[3]
    assert '12.345' in audit_row[3]

def test_default_users(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT user_id, full_name, email, role FROM Users WHERE user_id = 1;")
    user = cursor.fetchone()
    assert user is not None, "Default user with ID 1 does not exist"
    assert user[1] == 'Lead DBA Analyst'
    assert user[3] == 'ADMIN'

def test_query_catalog_and_sql_validity(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT query_id, query_name, query_sql FROM QueryCatalog ORDER BY query_id ASC;")
    queries = cursor.fetchall()
    assert len(queries) >= 5, f"Expected at least 5 catalog queries, found {len(queries)}"
    
    # Test each query executes successfully against DemoRecords without SQL syntax errors
    for q_id, q_name, q_sql in queries:
        try:
            cursor.execute(f"EXPLAIN QUERY PLAN {q_sql}")
            plan = cursor.fetchall()
            assert len(plan) > 0, f"Query {q_id} ({q_name}) returned empty EXPLAIN plan"
            
            # Execute actual query with LIMIT 10 to verify syntax against DemoRecords
            cursor.execute(f"SELECT * FROM ({q_sql}) LIMIT 10")
            rows = cursor.fetchall()
            assert isinstance(rows, list)
        except Exception as e:
            pytest.fail(f"Query {q_id} '{q_name}' failed to execute: {e}\nSQL: {q_sql}")

def test_demo_records_populated(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM DemoRecords;")
    count = cursor.fetchone()[0]
    assert count >= 10000, f"DemoRecords has insufficient rows: {count}"
