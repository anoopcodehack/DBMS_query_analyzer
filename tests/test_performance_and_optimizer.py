"""
Tests for query timing accuracy, execution plan analysis, and optimization explanations.
"""
import sqlite3
import pytest
from app import (
    run_benchmark_test,
    generate_plan_explanation,
    SQLITE_PATH
)

def test_run_benchmark_test_timing_accuracy():
    """Validates that monotonic timing records positive elapsed times."""
    query_sql = "SELECT record_id, category, status, amount FROM DemoRecords WHERE status = 'ACTIVE' LIMIT 500"
    result = run_benchmark_test(query_sql, "MONOTONIC_TIMING_TEST", 1)
    
    assert "elapsed_ms" in result
    assert result["elapsed_ms"] >= 0.0
    assert result["rows_returned"] > 0
    assert "plan" in result
    assert "run_id" in result
    assert "result_id" in result

def test_plan_explanation_speedup_calculation():
    """Validates speedup formula ((baseline - optimized) / baseline) * 100."""
    baseline = 100.0
    optimized = 25.0
    exp = generate_plan_explanation(baseline, optimized, {}, {}, "Test Query")
    
    assert exp["speedup_pct"] == 75.0
    assert "O(N)" in exp["complexity_shift"]
    assert "O(log N)" in exp["complexity_shift"]
    assert "ALL" in exp["access_transition"]
    assert "ref" in exp["access_transition"]
    assert "75.0%" in exp["formula"]

def test_plan_explanation_edge_cases():
    # Zero baseline
    exp_zero = generate_plan_explanation(0.0, 10.0, {}, {}, "Edge Query")
    assert exp_zero["speedup_pct"] == 0.0
    
    # Negative speedup (optimized slower than baseline)
    exp_slower = generate_plan_explanation(10.0, 15.0, {}, {}, "Edge Query")
    assert exp_slower["speedup_pct"] == -50.0

def test_sqlite_explain_query_plan_distinguishes_scan_and_index():
    """
    Validates that SQLite EXPLAIN QUERY PLAN detects Full Table Scan vs Index Search.
    """
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()
    
    # 1. Drop all non-automatic indexes on DemoRecords to guarantee a pure baseline scan
    cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='DemoRecords' AND name NOT LIKE 'sqlite_autoindex%';")
    existing_indexes = cursor.fetchall()
    for (idx,) in existing_indexes:
        cursor.execute(f"DROP INDEX IF EXISTS {idx}")
    conn.commit()
    
    # EXPLAIN should show SCAN
    cursor.execute("EXPLAIN QUERY PLAN SELECT record_id, category, status FROM DemoRecords WHERE status = 'ACTIVE'")
    baseline_plan = cursor.fetchall()
    conn.close()
    
    plan_details = " ".join(str(row[3]) for row in baseline_plan)
    assert "SCAN" in plan_details, f"Expected SCAN in baseline plan, got: {plan_details}"
    
    # 2. Create index
    conn = sqlite3.connect(SQLITE_PATH)
    cursor = conn.cursor()
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_demo_records_status ON DemoRecords(status)")
    conn.commit()
    
    cursor.execute("EXPLAIN QUERY PLAN SELECT record_id, category, status FROM DemoRecords WHERE status = 'ACTIVE'")
    indexed_plan = cursor.fetchall()
    conn.close()
    
    opt_details = " ".join(str(row[3]) for row in indexed_plan)
    assert "USING INDEX" in opt_details or "SEARCH" in opt_details, (
        f"Expected SEARCH / USING INDEX in optimized plan, got: {opt_details}"
    )
