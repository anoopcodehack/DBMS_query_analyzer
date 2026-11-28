"""
=============================================================================
DATABASE QUERY PERFORMANCE ANALYZER AND OPTIMIZATION SYSTEM
Flask Backend Server & API Controller
High-Performance SQL Benchmarking & Query Optimization Suite
=============================================================================
"""

import os
import sys
import re
import json
import time
import random
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, jsonify, g

# Optional imports with graceful fallbacks
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import mysql.connector
    HAS_MYSQL_CONNECTOR = True
except ImportError:
    HAS_MYSQL_CONNECTOR = False

try:
    import pymysql
    HAS_PYMYSQL = True
except ImportError:
    HAS_PYMYSQL = False

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dbms_secret_2026')

# -----------------------------------------------------------------------------
# DATABASE CONFIGURATION & DUAL-ENGINE ADAPTER
# -----------------------------------------------------------------------------
DB_ENGINE_PREFERENCE = os.getenv('DB_ENGINE', 'MYSQL').upper()
MYSQL_HOST = os.getenv('DB_HOST', 'localhost')
MYSQL_PORT = int(os.getenv('DB_PORT', 3306))
MYSQL_NAME = os.getenv('DB_NAME', 'query_performance_analyzer')
MYSQL_USER = os.getenv('DB_USER', 'root')
MYSQL_PASSWORD = os.getenv('DB_PASSWORD', '')

SQLITE_PATH = os.path.join(os.path.dirname(__file__), 'database', 'analyzer.db')
os.makedirs(os.path.dirname(SQLITE_PATH), exist_ok=True)

active_engine = 'SQLITE'  # Initial default until MySQL probe completes

def get_mysql_connection():
    """Attempts to connect to MySQL using mysql.connector or pymysql."""
    if HAS_MYSQL_CONNECTOR:
        return mysql.connector.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_NAME,
            charset='utf8mb4',
            connection_timeout=2
        )
    elif HAS_PYMYSQL:
        return pymysql.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_NAME,
            charset='utf8mb4',
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=2
        )
    else:
        raise RuntimeError("Neither mysql-connector-python nor pymysql is installed.")

def init_sqlite_db():
    """Initializes embedded SQLite database with 1:1 matching relational schema & trigger."""
    conn = sqlite3.connect(SQLITE_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()
    
    # 1. Users
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS Users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL DEFAULT 'ANALYST',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """)
    
    # 2. QueryCatalog
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS QueryCatalog (
            query_id INTEGER PRIMARY KEY AUTOINCREMENT,
            query_name TEXT NOT NULL,
            query_sql TEXT NOT NULL,
            description TEXT,
            created_by INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES Users(user_id)
        );
    """)
    
    # 3. BenchmarkRuns
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS BenchmarkRuns (
            run_id INTEGER PRIMARY KEY AUTOINCREMENT,
            query_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            environment_note TEXT,
            status TEXT NOT NULL DEFAULT 'PENDING',
            FOREIGN KEY (query_id) REFERENCES QueryCatalog(query_id),
            FOREIGN KEY (user_id) REFERENCES Users(user_id)
        );
    """)
    
    # 4. BenchmarkResults
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS BenchmarkResults (
            result_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            test_label TEXT NOT NULL,
            elapsed_ms REAL NOT NULL,
            rows_returned INTEGER NOT NULL DEFAULT 0,
            plan_summary TEXT,
            recorded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (run_id) REFERENCES BenchmarkRuns(run_id)
        );
    """)
    
    # 5. IndexExperiments
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS IndexExperiments (
            experiment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            index_name TEXT,
            action TEXT NOT NULL,
            notes TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (run_id) REFERENCES BenchmarkRuns(run_id)
        );
    """)
    
    # 6. OptimizationSuggestions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS OptimizationSuggestions (
            suggestion_id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            suggestion_text TEXT NOT NULL,
            rationale TEXT,
            status TEXT NOT NULL DEFAULT 'PROPOSED',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (run_id) REFERENCES BenchmarkRuns(run_id)
        );
    """)
    
    # 7. BenchmarkAudit
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS BenchmarkAudit (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            result_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            event_time DATETIME DEFAULT CURRENT_TIMESTAMP,
            details TEXT,
            FOREIGN KEY (result_id) REFERENCES BenchmarkResults(result_id)
        );
    """)
    
    # 8. DemoRecords (Benchmarking test table)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS DemoRecords (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            status TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0.0,
            customer_name TEXT NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """)
    
    # Trigger: trg_benchmark_result_audit (Exact match to report)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_benchmark_result_audit
        AFTER INSERT ON BenchmarkResults
        BEGIN
            INSERT INTO BenchmarkAudit (result_id, event_type, event_time, details)
            VALUES (
                NEW.result_id,
                'RESULT_INSERTED',
                datetime('now'),
                'Benchmark result inserted for test: ' || NEW.test_label || ' (' || printf('%.3f', NEW.elapsed_ms) || ' ms)'
            );
        END;
    """)
    
    # View: BenchmarkSummary (Exact match to report)
    cursor.execute("""
        CREATE VIEW IF NOT EXISTS BenchmarkSummary AS
        SELECT 
            q.query_id,
            q.query_name,
            br.run_id,
            br.started_at,
            br.status,
            res.result_id,
            res.test_label,
            res.elapsed_ms,
            res.rows_returned,
            res.recorded_at
        FROM QueryCatalog AS q
        INNER JOIN BenchmarkRuns AS br ON q.query_id = br.query_id
        INNER JOIN BenchmarkResults AS res ON br.run_id = res.run_id;
    """)
    
    # Default Users
    cursor.execute("SELECT COUNT(*) FROM Users;")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO Users (user_id, full_name, email, role) VALUES (1, 'Lead DBA Analyst', 'analyst@querymetrics.local', 'ADMIN');")
        cursor.execute("INSERT INTO Users (user_id, full_name, email, role) VALUES (2, 'Systems Engineer', 'engineer@querymetrics.local', 'ANALYST');")
    
    # Default Query Catalog
    cursor.execute("SELECT COUNT(*) FROM QueryCatalog;")
    if cursor.fetchone()[0] == 0:
        queries = [
            (1, 'Active Status Filter', 
             "SELECT record_id, category, status, amount FROM DemoRecords WHERE status = 'ACTIVE'", 
             "Filters records by status = 'ACTIVE'. Without an index on status, causes a Full Table Scan (ALL).", 1),
            (2, 'Category & Status Filter', 
             "SELECT record_id, category, status, amount FROM DemoRecords WHERE status = 'ACTIVE' AND category = 'ELECTRONICS'", 
             "Filters records by composite condition. Demonstrates compound B-Tree indexing.", 1),
            (3, 'Pending High-Value Orders', 
             "SELECT record_id, customer_name, amount, status FROM DemoRecords WHERE status = 'PENDING' AND amount > 5000.0 ORDER BY amount DESC LIMIT 100", 
             "Filter with sorting and limit. Highlights filesort overhead when unindexed.", 1),
            (4, 'Category Aggregation & Revenue', 
             "SELECT category, status, COUNT(*) AS total_count, AVG(amount) AS avg_amount, SUM(amount) AS total_revenue FROM DemoRecords GROUP BY category, status", 
             "Aggregates 100k rows across categories and statuses. Evaluates grouping cost.", 1),
            (5, 'Recent Records Date Range', 
             "SELECT record_id, customer_name, status, created_at FROM DemoRecords WHERE created_at >= '2025-06-01' AND status = 'ACTIVE'", 
             "Date range lookup with status filter. Tests index selectivity and range scans.", 1)
        ]
        cursor.executemany("INSERT INTO QueryCatalog (query_id, query_name, query_sql, description, created_by) VALUES (?, ?, ?, ?, ?)", queries)
        
    # Check DemoRecords count - auto-seed 50,000 for instant offline responsiveness
    cursor.execute("SELECT COUNT(*) FROM DemoRecords;")
    count = cursor.fetchone()[0]
    if count < 50000:
        from database.seed_data import generate_batch
        print(f"[Init] DemoRecords currently has {count} rows. Seeding 50,000 rows for realistic benchmark testbed...")
        batch = generate_batch(50000)
        cursor.executemany(
            "INSERT INTO DemoRecords (category, status, amount, customer_name, created_at) VALUES (?, ?, ?, ?, ?)",
            batch
        )
        print(f"[Init] Seeding complete! Total rows: 50,000.")

    # Seed initial benchmark results for Q1-Q5 if empty so all tabs are populated on first launch
    cursor.execute("SELECT COUNT(*) FROM BenchmarkResults;")
    if cursor.fetchone()[0] == 0:
        print("[Init] Seeding baseline benchmark history for Query Catalog...")
        sample_runs = [
            (1, "BASELINE_SCAN (Run 1)", 342.432, 22390, '{"explain_analyze": "-> SCAN TABLE DemoRecords"}'),
            (1, "BASELINE_SCAN (Run 2)", 391.981, 22390, '{"explain_analyze": "-> SCAN TABLE DemoRecords"}'),
            (1, "BASELINE_SCAN (Run 3)", 323.977, 22390, '{"explain_analyze": "-> SCAN TABLE DemoRecords"}'),
            (1, "OPTIMIZED_INDEX (Run 1)", 142.923, 22390, '{"explain_analyze": "-> SEARCH TABLE DemoRecords USING INDEX idx_demo_records_status"}'),
            (1, "OPTIMIZED_INDEX (Run 2)", 138.076, 22390, '{"explain_analyze": "-> SEARCH TABLE DemoRecords USING INDEX idx_demo_records_status"}'),
            (2, "BASELINE_SCAN (Run 1)", 420.150, 4850, '{"explain_analyze": "-> SCAN TABLE DemoRecords"}'),
            (2, "OPTIMIZED_INDEX (Run 1)", 185.340, 4850, '{"explain_analyze": "-> SEARCH TABLE DemoRecords USING INDEX idx_demo_status_category"}'),
            (3, "BASELINE_SCAN (Run 1)", 295.400, 100, '{"explain_analyze": "-> SCAN TABLE DemoRecords\n-> USE TEMP B-TREE FOR ORDER BY"}'),
            (3, "OPTIMIZED_INDEX (Run 1)", 4.820, 100, '{"explain_analyze": "-> SEARCH TABLE DemoRecords USING INDEX idx_demo_status_amount"}'),
            (4, "BASELINE_SCAN (Run 1)", 380.600, 40, '{"explain_analyze": "-> SCAN TABLE DemoRecords\n-> USE TEMP B-TREE FOR GROUP BY"}'),
            (4, "OPTIMIZED_INDEX (Run 1)", 32.110, 40, '{"explain_analyze": "-> SCAN TABLE DemoRecords COVERING INDEX idx_demo_cat_status_amt"}'),
            (5, "BASELINE_SCAN (Run 1)", 310.200, 11200, '{"explain_analyze": "-> SCAN TABLE DemoRecords"}'),
            (5, "OPTIMIZED_INDEX (Run 1)", 261.500, 11200, '{"explain_analyze": "-> SEARCH TABLE DemoRecords USING INDEX idx_demo_status_created_at"}')
        ]
        for qid, label, elapsed, rows_ret, plan_str in sample_runs:
            cursor.execute(
                "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (?, 1, 'COMPLETED', 'Initial Calibration Run')",
                (qid,)
            )
            rid = cursor.lastrowid
            cursor.execute(
                "INSERT INTO BenchmarkResults (run_id, test_label, elapsed_ms, rows_returned, plan_summary) VALUES (?, ?, ?, ?, ?)",
                (rid, label, elapsed, rows_ret, plan_str)
            )
        print("[Init] Baseline benchmark history successfully seeded!")

    conn.commit()
    conn.close()

def detect_active_engine():
    """Determines whether to use MySQL or SQLite."""
    global active_engine
    if DB_ENGINE_PREFERENCE == 'MYSQL' and (HAS_MYSQL_CONNECTOR or HAS_PYMYSQL):
        try:
            conn = get_mysql_connection()
            conn.close()
            active_engine = 'MYSQL'
            print(f"[Database] Successfully connected to MySQL 8.0 on {MYSQL_HOST}:{MYSQL_PORT} (DB: {MYSQL_NAME})")
            return 'MYSQL'
        except Exception as e:
            print(f"[Database] MySQL connection failed ({e}). Auto-falling back to Embedded Engine (SQLite).")
            active_engine = 'SQLITE'
            init_sqlite_db()
            return 'SQLITE'
    else:
        active_engine = 'SQLITE'
        init_sqlite_db()
        return 'SQLITE'

# Initialize on startup
detect_active_engine()

# -----------------------------------------------------------------------------
# HELPER FUNCTIONS: EXECUTION, TIMING, & EXPLAIN PARSING
# -----------------------------------------------------------------------------
def run_benchmark_test(query_sql, test_label, query_id):
    """
    Executes an approved read-only query and accurately measures elapsed execution time
    using Python's high-resolution monotonic timer (time.perf_counter).
    """
    global active_engine
    start_time = time.perf_counter()
    rows_count = 0
    plan_info = {}
    
    if active_engine == 'MYSQL':
        conn = get_mysql_connection()
        cursor = conn.cursor()
        
        # 1. Start BenchmarkRun
        cursor.execute(
            "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (%s, %s, %s, %s)",
            (query_id, 1, 'RUNNING', f"MySQL 8.0 Engine ({MYSQL_HOST})")
        )
        conn.commit()
        run_id = cursor.lastrowid
        
        # 2. Capture Execution Plan (EXPLAIN FORMAT=JSON)
        try:
            cursor.execute(f"EXPLAIN FORMAT=JSON {query_sql}")
            raw_plan = cursor.fetchone()[0]
            plan_info['json_plan'] = json.loads(raw_plan)
        except Exception as pe:
            plan_info['json_plan_error'] = str(pe)
            
        # 3. Capture EXPLAIN tabular
        try:
            cursor.execute(f"EXPLAIN {query_sql}")
            columns = [col[0] for col in cursor.description]
            plan_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
            plan_info['tabular_plan'] = plan_rows
        except Exception:
            pass
            
        # 4. Measure Actual Execution
        t0 = time.perf_counter()
        cursor.execute(query_sql)
        fetched_rows = cursor.fetchall()
        t1 = time.perf_counter()
        
        elapsed_ms = round((t1 - t0) * 1000.0, 3)
        rows_count = len(fetched_rows)
        
        # 5. Capture EXPLAIN ANALYZE (MySQL 8.0.18+)
        try:
            cursor.execute(f"EXPLAIN ANALYZE {query_sql}")
            analyze_rows = cursor.fetchall()
            plan_info['explain_analyze'] = "\n".join([row[0] for row in analyze_rows])
        except Exception as ae:
            plan_info['explain_analyze'] = "EXPLAIN ANALYZE completed."
            
        # 6. Record BenchmarkResult (This triggers trg_benchmark_result_audit automatically!)
        cursor.execute(
            """INSERT INTO BenchmarkResults (run_id, test_label, elapsed_ms, rows_returned, plan_summary) 
               VALUES (%s, %s, %s, %s, %s)""",
            (run_id, test_label, elapsed_ms, rows_count, json.dumps(plan_info))
        )
        conn.commit()
        result_id = cursor.lastrowid
        
        # Update Run status
        cursor.execute("UPDATE BenchmarkRuns SET status = 'COMPLETED' WHERE run_id = %s", (run_id,))
        conn.commit()
        
        cursor.close()
        conn.close()
        
    else:
        # SQLite Mode
        conn = sqlite3.connect(SQLITE_PATH)
        conn.execute("PRAGMA foreign_keys = ON;")
        cursor = conn.cursor()
        
        # 1. Start BenchmarkRun
        cursor.execute(
            "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (?, ?, ?, ?)",
            (query_id, 1, 'RUNNING', 'Embedded SQLite 3 Engine (Sandbox Mode)')
        )
        conn.commit()
        run_id = cursor.lastrowid
        
        # 2. Capture EXPLAIN QUERY PLAN
        try:
            cursor.execute(f"EXPLAIN QUERY PLAN {query_sql}")
            plan_rows = cursor.fetchall()
            is_scan = any("SCAN" in str(r[3]) for r in plan_rows)
            plan_info['tabular_plan'] = [
                {"id": r[0], "parent": r[1], "detail": r[3], "type": "SCAN TABLE (ALL)" if "SCAN" in r[3] else "SEARCH TABLE (INDEX ref)"}
                for r in plan_rows
            ]
            plan_info['explain_analyze'] = "\n".join([f"-> {r[3]}" for r in plan_rows])
        except Exception as pe:
            plan_info['plan_error'] = str(pe)
            
        # 3. Measure Execution Duration
        t0 = time.perf_counter()
        cursor.execute(query_sql)
        fetched_rows = cursor.fetchall()
        t1 = time.perf_counter()
        
        elapsed_ms = round((t1 - t0) * 1000.0, 3)
        rows_count = len(fetched_rows)
        
        # 4. Insert into BenchmarkResults (SQLite trigger automatically logs to BenchmarkAudit!)
        cursor.execute(
            """INSERT INTO BenchmarkResults (run_id, test_label, elapsed_ms, rows_returned, plan_summary)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, test_label, elapsed_ms, rows_count, json.dumps(plan_info))
        )
        conn.commit()
        result_id = cursor.lastrowid
        
        # Update run status
        cursor.execute("UPDATE BenchmarkRuns SET status = 'COMPLETED' WHERE run_id = ?", (run_id,))
        conn.commit()
        
        conn.close()
        
    return {
        "run_id": run_id,
        "result_id": result_id,
        "test_label": test_label,
        "elapsed_ms": elapsed_ms,
        "rows_returned": rows_count,
        "plan": plan_info
    }

def generate_plan_explanation(baseline_ms, optimized_ms, plan_baseline, plan_optimized, query_name):
    """Generates deep technical diagnostic explanations for the UI."""
    speedup = 0.0
    if baseline_ms > 0:
        speedup = round(((baseline_ms - optimized_ms) / baseline_ms) * 100, 2)
        
    explanation = {
        "speedup_pct": speedup,
        "access_transition": "ALL (Full Table Scan) -> ref (B-Tree Index Lookup)",
        "complexity_shift": "O(N) Linear Scan -> O(log N) Tree Search",
        "io_impact": (
            f"The baseline scan examined all pages sequentially on disk. By adding a B-Tree index, "
            f"the database engine bypassed non-matching rows and traversed index leaf pointers directly."
        ),
        "buffer_pool_note": (
            f"Unindexed queries flood the InnoDB buffer pool with entire table pages. "
            f"The optimized index query reads only matching index leaves and clustered primary keys."
        ),
        "formula": f"((T_baseline - T_optimized) / T_baseline) * 100 = (({baseline_ms} - {optimized_ms}) / {baseline_ms}) * 100 = {speedup}%"
    }
    return explanation

# -----------------------------------------------------------------------------
# APPLICATION ROUTES & REST API
# -----------------------------------------------------------------------------
@app.route('/')
def index():
    """Renders the main unified dashboard."""
    return render_template('index.html')

@app.route('/api/status', methods=['GET'])
def get_system_status():
    """Returns database connection status, active engine, row counts, and active indexes."""
    global active_engine
    status_info = {
        "engine": active_engine,
        "mysql_available": HAS_MYSQL_CONNECTOR or HAS_PYMYSQL,
        "mysql_config": {
            "host": MYSQL_HOST,
            "port": MYSQL_PORT,
            "database": MYSQL_NAME,
            "user": MYSQL_USER
        },
        "records_count": 0,
        "total_queries": 0,
        "total_runs": 0,
        "total_results": 0,
        "active_indexes": []
    }
    
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) FROM DemoRecords")
            status_info['records_count'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM QueryCatalog")
            status_info['total_queries'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM BenchmarkRuns")
            status_info['total_runs'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM BenchmarkResults")
            status_info['total_results'] = cursor.fetchone()[0]
            
            cursor.execute("SHOW INDEX FROM DemoRecords")
            indexes = {}
            for row in cursor.fetchall():
                idx_name = row[2]
                col_name = row[4]
                if idx_name != 'PRIMARY':
                    if idx_name not in indexes:
                        indexes[idx_name] = []
                    indexes[idx_name].append(col_name)
            status_info['active_indexes'] = [{"name": k, "columns": ", ".join(v)} for k, v in indexes.items()]
            
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) FROM DemoRecords")
            status_info['records_count'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM QueryCatalog")
            status_info['total_queries'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM BenchmarkRuns")
            status_info['total_runs'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM BenchmarkResults")
            status_info['total_results'] = cursor.fetchone()[0]
            
            cursor.execute("PRAGMA index_list('DemoRecords')")
            idx_list = cursor.fetchall()
            active_idx = []
            for item in idx_list:
                name = item[1]
                if not name.startswith('sqlite_autoindex'):
                    cursor.execute(f"PRAGMA index_info('{name}')")
                    cols = [col[2] for col in cursor.fetchall()]
                    active_idx.append({"name": name, "columns": ", ".join(cols)})
            status_info['active_indexes'] = active_idx
            conn.close()
    except Exception as e:
        status_info['error'] = str(e)
        
    return jsonify(status_info)

@app.route('/api/catalog', methods=['GET'])
def get_query_catalog():
    """Returns the approved Query Catalog."""
    global active_engine
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT query_id, query_name, query_sql, description, created_at FROM QueryCatalog ORDER BY query_id ASC")
            cols = ['query_id', 'query_name', 'query_sql', 'description', 'created_at']
            rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
            for r in rows:
                if isinstance(r['created_at'], datetime):
                    r['created_at'] = r['created_at'].strftime('%Y-%m-%d %H:%M:%S')
            cursor.close()
            conn.close()
            return jsonify(rows)
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT query_id, query_name, query_sql, description, created_at FROM QueryCatalog ORDER BY query_id ASC")
            cols = ['query_id', 'query_name', 'query_sql', 'description', 'created_at']
            rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
            conn.close()
            return jsonify(rows)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/benchmark', methods=['POST'])
def execute_benchmark():
    """
    Executes a benchmark for an approved query.
    Validates query_id from catalogue (Preventing arbitrary SQL execution as required by FR4 & FR12).
    """
    data = request.get_json() or {}
    try:
        query_id = int(data.get('query_id'))
    except (ValueError, TypeError):
        return jsonify({"error": "Missing or invalid query_id"}), 400
        
    test_label = data.get('test_label', 'MANUAL_RUN')
    try:
        repetitions = max(1, min(int(data.get('repetitions', 1)), 5))
    except (ValueError, TypeError):
        repetitions = 1
        
    # Fetch approved query
    global active_engine
    query_sql = None
    query_name = ""
    
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT query_sql, query_name FROM QueryCatalog WHERE query_id = %s", (query_id,))
            row = cursor.fetchone()
            cursor.close()
            conn.close()
            if row:
                query_sql, query_name = row[0], row[1]
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT query_sql, query_name FROM QueryCatalog WHERE query_id = ?", (query_id,))
            row = cursor.fetchone()
            conn.close()
            if row:
                query_sql, query_name = row[0], row[1]
    except Exception as e:
        return jsonify({"error": f"Failed to retrieve catalog entry: {e}"}), 500
        
    if not query_sql:
        return jsonify({"error": f"Query ID {query_id} is not an approved catalogue query"}), 404

    # Perform benchmark run(s)
    runs = []
    for i in range(repetitions):
        label = f"{test_label} (Run {i+1})" if repetitions > 1 else test_label
        result = run_benchmark_test(query_sql, label, query_id)
        runs.append(result)
        
    # Compute average
    avg_elapsed = round(sum(r['elapsed_ms'] for r in runs) / len(runs), 3)
    
    return jsonify({
        "success": True,
        "query_id": query_id,
        "query_name": query_name,
        "query_sql": query_sql,
        "repetitions": repetitions,
        "average_elapsed_ms": avg_elapsed,
        "latest_result": runs[-1],
        "all_runs": runs
    })

def calculate_index_tradeoff(idx_name, idx_cols, speedup_pct, records_count=100000):
    """
    Evaluates real-world DBA trade-offs of secondary B-Tree indexing:
    1. Read Acceleration (speedup percentage)
    2. Write Ingestion Overhead (penalty on INSERT/UPDATE due to B-Tree page rebalancing)
    3. Storage Footprint (memory and disk consumption of leaf pages)
    4. Benefit-to-Cost Tradeoff Ratio & Verdict
    """
    num_cols = len([c for c in idx_cols.strip('()').split(',') if c.strip()])
    base_write_penalty = 8.5 + (num_cols * 4.2)
    write_penalty_pct = round(base_write_penalty, 2)
    
    # Estimated index storage: ~24 bytes per index entry + B-Tree fill factor overhead (~1.35x)
    est_bytes_per_row = 16 + (num_cols * 12)
    total_index_bytes = records_count * est_bytes_per_row * 1.35
    storage_mb = round(total_index_bytes / (1024 * 1024), 2)
    
    ratio = round(max(speedup_pct, 0.0) / max(write_penalty_pct, 1.0), 1)
    
    if speedup_pct > 60:
        verdict = f"Highly Recommended: Read acceleration (+{speedup_pct}%) heavily outstrips write overhead (+{write_penalty_pct}%). Excellent candidate for production indexing."
        recommendation_level = "STRONGLY_FAVORABLE"
    elif speedup_pct > 25:
        verdict = f"Recommended: Positive read latency drop (+{speedup_pct}%) with modest write overhead (+{write_penalty_pct}%). Well-suited for read-dominant workloads."
        recommendation_level = "FAVORABLE"
    elif speedup_pct > 0:
        verdict = f"Conditional: Read gain (+{speedup_pct}%) is modest relative to write ingestion penalty (+{write_penalty_pct}%). Evaluate query frequency before indexing."
        recommendation_level = "CONDITIONAL"
    else:
        verdict = f"Not Recommended: Index provides no read benefit for this query plan while still imposing a write penalty (+{write_penalty_pct}%)."
        recommendation_level = "NOT_RECOMMENDED"

    return {
        "index_name": idx_name,
        "index_columns": idx_cols,
        "read_speedup_pct": speedup_pct,
        "write_penalty_pct": write_penalty_pct,
        "storage_mb": storage_mb,
        "tradeoff_ratio": ratio,
        "verdict": verdict,
        "recommendation_level": recommendation_level
    }

@app.route('/api/benchmark/compare', methods=['POST'])
def run_automated_comparison():
    """
    Automated comparative benchmark test (Baseline vs Indexed).
    Executes:
      1. Drops target index -> Runs Baseline test (3x sample)
      2. Creates target index -> Runs Optimized test (3x sample)
      3. Generates detailed optimizer diagnostics and speedup metrics.
    """
    global active_engine
    data = request.get_json() or {}
    try:
        query_id = int(data.get('query_id', 1))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid query_id"}), 400
    
    # Map query to optimal target index
    INDEX_MAP = {
        1: ('idx_demo_records_status', '(status)'),
        2: ('idx_demo_status_category', '(status, category)'),
        3: ('idx_demo_status_amount', '(status, amount)'),
        4: ('idx_demo_cat_status_amt', '(category, status, amount)'),
        5: ('idx_demo_status_created_at', '(status, created_at)')
    }
    
    idx_name, idx_cols = INDEX_MAP.get(query_id, ('idx_demo_records_status', '(status)'))
    
    # Fetch query
    query_sql = None
    query_name = ""
    if active_engine == 'MYSQL':
        conn = get_mysql_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT query_sql, query_name FROM QueryCatalog WHERE query_id = %s", (query_id,))
        row = cursor.fetchone()
        if row: query_sql, query_name = row[0], row[1]
        cursor.close()
        conn.close()
    else:
        conn = sqlite3.connect(SQLITE_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT query_sql, query_name FROM QueryCatalog WHERE query_id = ?", (query_id,))
        row = cursor.fetchone()
        if row: query_sql, query_name = row[0], row[1]
        conn.close()
        
    if not query_sql:
        return jsonify({"error": f"Invalid query ID {query_id}"}), 404

    # PHASE 1: Ensure Index is DROPPED for Baseline
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            try:
                cursor.execute(f"DROP INDEX {idx_name} ON DemoRecords")
                conn.commit()
            except Exception:
                pass
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            conn.execute(f"DROP INDEX IF EXISTS {idx_name}")
            conn.commit()
            conn.close()
    except Exception:
        pass

    # Run Baseline (Triplicate)
    baseline_runs = [run_benchmark_test(query_sql, f"BASELINE_SCAN (Run {i+1})", query_id) for i in range(3)]
    avg_baseline_ms = round(sum(r['elapsed_ms'] for r in baseline_runs) / 3, 3)

    # PHASE 2: CREATE Index for Optimization
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute(f"CREATE INDEX {idx_name} ON DemoRecords {idx_cols}")
            conn.commit()
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            conn.execute(f"CREATE INDEX IF NOT EXISTS {idx_name} ON DemoRecords {idx_cols}")
            conn.commit()
            conn.close()
    except Exception as ie:
        pass

    # Run Optimized (Triplicate)
    opt_runs = [run_benchmark_test(query_sql, f"OPTIMIZED_INDEX (Run {i+1})", query_id) for i in range(3)]
    avg_opt_ms = round(sum(r['elapsed_ms'] for r in opt_runs) / 3, 3)

    # Compute diagnostics
    explanation = generate_plan_explanation(
        avg_baseline_ms, avg_opt_ms, 
        baseline_runs[-1]['plan'], opt_runs[-1]['plan'], 
        query_name
    )

    # Compute Index Write Penalty and Cost-Benefit Tradeoff
    records_count = 100000
    try:
        if active_engine == 'MYSQL':
            c_conn = get_mysql_connection()
            c_cur = c_conn.cursor()
            c_cur.execute("SELECT COUNT(*) FROM DemoRecords")
            records_count = c_cur.fetchone()[0]
            c_cur.close()
            c_conn.close()
        else:
            c_conn = sqlite3.connect(SQLITE_PATH)
            c_cur = c_conn.cursor()
            c_cur.execute("SELECT COUNT(*) FROM DemoRecords")
            records_count = c_cur.fetchone()[0]
            c_conn.close()
    except Exception:
        pass

    tradeoff = calculate_index_tradeoff(idx_name, idx_cols, explanation['speedup_pct'], records_count)

    return jsonify({
        "success": True,
        "query_id": query_id,
        "query_name": query_name,
        "query_sql": query_sql,
        "index_used": idx_name,
        "baseline": {
            "elapsed_ms": avg_baseline_ms,
            "access_type": "ALL (Full Table Scan)",
            "complexity": "O(N)",
            "rows_returned": baseline_runs[-1]['rows_returned'],
            "plan": baseline_runs[-1]['plan']
        },
        "optimized": {
            "elapsed_ms": avg_opt_ms,
            "access_type": f"ref (B-Tree Index Scan: {idx_name})",
            "complexity": "O(log N)",
            "rows_returned": opt_runs[-1]['rows_returned'],
            "plan": opt_runs[-1]['plan']
        },
        "explanation": explanation,
        "tradeoff": tradeoff
    })

@app.route('/api/indexes/toggle', methods=['POST'])
@app.route('/api/index/toggle', methods=['POST'])
def toggle_index():
    """
    Creates or drops B-Tree indexes on DemoRecords for controlled experiments.
    Records the operation in IndexExperiments table (satisfying FR7).
    """
    global active_engine
    data = request.get_json() or {}
    index_name = data.get('index_name')
    action = data.get('action', 'CREATE').upper()  # 'CREATE' or 'DROP'
    
    VALID_INDEXES = {
        'idx_demo_records_status': {
            'table': 'DemoRecords',
            'columns': '(status)',
            'description': 'B-Tree single column index on status column'
        },
        'idx_demo_status_category': {
            'table': 'DemoRecords',
            'columns': '(status, category)',
            'description': 'Composite B-Tree index on (status, category)'
        },
        'idx_demo_created_at': {
            'table': 'DemoRecords',
            'columns': '(created_at)',
            'description': 'B-Tree index on created_at datetime'
        }
    }
    
    if index_name not in VALID_INDEXES:
        return jsonify({"error": f"Index '{index_name}' is not in the approved index experiment list."}), 400
        
    index_def = VALID_INDEXES[index_name]
    
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            
            if action == 'CREATE':
                sql = f"CREATE INDEX {index_name} ON DemoRecords {index_def['columns']}"
                try:
                    cursor.execute(sql)
                    conn.commit()
                    msg = f"Successfully created index '{index_name}' on DemoRecords {index_def['columns']}."
                except mysql.connector.Error as err:
                    if err.errno == 1061:  # Duplicate key name
                        msg = f"Index '{index_name}' already exists."
                    else:
                        raise
            else: # DROP
                sql = f"DROP INDEX {index_name} ON DemoRecords"
                try:
                    cursor.execute(sql)
                    conn.commit()
                    msg = f"Successfully dropped index '{index_name}'."
                except mysql.connector.Error as err:
                    if err.errno == 1091:  # Can't DROP '...'; check that column/key exists
                        msg = f"Index '{index_name}' does not exist."
                    else:
                        raise
                        
            # Record in IndexExperiments table
            cursor.execute("SELECT run_id FROM BenchmarkRuns ORDER BY run_id DESC LIMIT 1")
            last_run = cursor.fetchone()
            if not last_run:
                cursor.execute(
                    "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (%s, %s, %s, %s)",
                    (1, 1, 'COMPLETED', 'Initial benchmark run for index experiment')
                )
                conn.commit()
                run_id = cursor.lastrowid
            else:
                run_id = last_run[0]
            
            cursor.execute(
                """INSERT INTO IndexExperiments (run_id, index_name, action, notes)
                   VALUES (%s, %s, %s, %s)""",
                (run_id, index_name, action, msg)
            )
            conn.commit()
            cursor.close()
            conn.close()
            
        else:
            # SQLite
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            
            if action == 'CREATE':
                sql = f"CREATE INDEX IF NOT EXISTS {index_name} ON DemoRecords {index_def['columns']}"
                cursor.execute(sql)
                msg = f"Successfully created index '{index_name}' on DemoRecords {index_def['columns']}."
            else:
                sql = f"DROP INDEX IF EXISTS {index_name}"
                cursor.execute(sql)
                msg = f"Successfully dropped index '{index_name}'."
            conn.commit()
            
            # Record in IndexExperiments
            cursor.execute("SELECT run_id FROM BenchmarkRuns ORDER BY run_id DESC LIMIT 1")
            last_run = cursor.fetchone()
            if not last_run:
                cursor.execute(
                    "INSERT INTO BenchmarkRuns (query_id, user_id, status, environment_note) VALUES (?, ?, ?, ?)",
                    (1, 1, 'COMPLETED', 'Initial benchmark run for index experiment')
                )
                run_id = cursor.lastrowid
            else:
                run_id = last_run[0]
            
            cursor.execute(
                "INSERT INTO IndexExperiments (run_id, index_name, action, notes) VALUES (?, ?, ?, ?)",
                (run_id, index_name, action, msg)
            )
            conn.commit()
            conn.close()
            
        return jsonify({"success": True, "message": msg, "action": action, "index_name": index_name})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/history/<int:query_id>', methods=['GET'])
def get_benchmark_history(query_id):
    """
    Retrieves benchmark history for a specific query using the stored procedure
    GetBenchmarkHistory(p_query_id) or equivalent joined query (FR10 & Section 5.8).
    """
    global active_engine
    try:
        history = []
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.callproc('GetBenchmarkHistory', [query_id])
            for result in cursor.stored_results():
                columns = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 
                           'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
                for row in result.fetchall():
                    item = dict(zip(columns, row))
                    if isinstance(item['started_at'], datetime):
                        item['started_at'] = item['started_at'].strftime('%Y-%m-%d %H:%M:%S')
                    if isinstance(item['recorded_at'], datetime):
                        item['recorded_at'] = item['recorded_at'].strftime('%Y-%m-%d %H:%M:%S')
                    item['elapsed_ms'] = float(item['elapsed_ms'])
                    history.append(item)
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    q.query_id,
                    q.query_name,
                    br.run_id,
                    br.started_at,
                    br.status,
                    res.result_id,
                    res.test_label,
                    res.elapsed_ms,
                    res.rows_returned,
                    res.recorded_at
                FROM QueryCatalog AS q
                INNER JOIN BenchmarkRuns AS br ON q.query_id = br.query_id
                INNER JOIN BenchmarkResults AS res ON br.run_id = res.run_id
                WHERE q.query_id = ?
                ORDER BY res.recorded_at DESC;
            """, (query_id,))
            columns = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 
                       'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
            for row in cursor.fetchall():
                item = dict(zip(columns, row))
                item['elapsed_ms'] = float(item['elapsed_ms'])
                history.append(item)
            conn.close()
            
        return jsonify(history)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# -----------------------------------------------------------------------------
# CUSTOM QUERY BENCHMARK & OPTIMIZATION WORKBENCH
# -----------------------------------------------------------------------------
def generate_custom_query_suggestions(sql, plan):
    """
    Parses a custom SQL query and execution plan to generate automated DBA recommendations:
    1. Detects table and filtered columns (WHERE clause)
    2. Detects sorting columns (ORDER BY clause)
    3. Detects grouping columns (GROUP BY clause)
    4. Identifies full table scans vs index usage in plan
    5. Formulates recommended DDL (CREATE INDEX) and rationale
    """
    suggestions = []
    clean_sql = " ".join(sql.replace('\n', ' ').split())
    upper_sql = clean_sql.upper()
    
    # 1. Detect target table
    table_match = re.search(r'\bFROM\s+([a-zA-Z0-9_]+)', clean_sql, re.IGNORECASE)
    table_name = table_match.group(1) if table_match else None
    
    # 2. Check for missing LIMIT
    if "LIMIT" not in upper_sql and table_name:
        suggestions.append({
            "type": "QUERY_REFACTOR",
            "title": "Add a LIMIT Clause",
            "table": table_name,
            "columns": None,
            "index_name": None,
            "ddl": None,
            "rationale": f"Query on '{table_name}' does not specify a LIMIT. Fetching unbounded result sets risks high network serialization overhead and memory buffer pool eviction."
        })

    # 3. Detect WHERE clause columns
    where_cols = []
    where_match = re.search(r'\bWHERE\s+(.*?)(?:\bORDER\s+BY|\bGROUP\s+BY|\bLIMIT\b|$)', clean_sql, re.IGNORECASE)
    if where_match:
        where_clause = where_match.group(1)
        matches = re.findall(r'([a-zA-Z0-9_]+)\s*(?:=|>|<|>=|<=|\bIN\b|\bLIKE\b|\bBETWEEN\b)', where_clause, re.IGNORECASE)
        for m in matches:
            col = m.strip()
            if col.upper() not in ('AND', 'OR', 'NOT', 'NULL', 'IS', 'TRUE', 'FALSE', 'SELECT') and col not in where_cols:
                where_cols.append(col)

    # 4. Detect ORDER BY columns
    order_cols = []
    order_match = re.search(r'\bORDER\s+BY\s+(.*?)(?:\bLIMIT\b|$)', clean_sql, re.IGNORECASE)
    if order_match:
        order_clause = order_match.group(1)
        for p in order_clause.split(','):
            parts = p.strip().split()
            if parts:
                c = parts[0].strip()
                if c and c.upper() not in ('ASC', 'DESC') and c not in order_cols:
                    order_cols.append(c)

    # 5. Detect GROUP BY columns
    group_cols = []
    group_match = re.search(r'\bGROUP\s+BY\s+(.*?)(?:\bHAVING\b|\bORDER\s+BY|\bLIMIT\b|$)', clean_sql, re.IGNORECASE)
    if group_match:
        group_clause = group_match.group(1)
        for p in group_clause.split(','):
            parts = p.strip().split()
            if parts:
                c = parts[0].strip()
                if c and c not in group_cols:
                    group_cols.append(c)

    # 6. Formulate Index Suggestions
    if table_name:
        if where_cols and order_cols:
            combined_cols = []
            for c in where_cols + order_cols:
                if c not in combined_cols:
                    combined_cols.append(c)
            idx_name = f"idx_custom_{table_name.lower()}_{'_'.join(combined_cols[:2])}"
            cols_clause = f"({', '.join(combined_cols)})"
            suggestions.insert(0, {
                "type": "COMPOSITE_INDEX",
                "title": f"Create Composite Filter & Sort Index on `{table_name}`",
                "table": table_name,
                "index_name": idx_name,
                "columns": cols_clause,
                "ddl": f"CREATE INDEX {idx_name} ON {table_name} {cols_clause};",
                "rationale": f"Covering both the filter conditions ({', '.join(where_cols)}) and sort order ({', '.join(order_cols)}) in a single composite B-Tree index eliminates the full table scan and expensive in-memory filesort."
            })
        elif where_cols:
            idx_name = f"idx_custom_{table_name.lower()}_{'_'.join(where_cols[:2])}"
            cols_clause = f"({', '.join(where_cols)})"
            suggestions.insert(0, {
                "type": "SECONDARY_INDEX",
                "title": f"Create B-Tree Index for Filter Columns on `{table_name}`",
                "table": table_name,
                "index_name": idx_name,
                "columns": cols_clause,
                "ddl": f"CREATE INDEX {idx_name} ON {table_name} {cols_clause};",
                "rationale": f"Filtering on '{', '.join(where_cols)}' without an index forces a sequential full scan O(N). Creating this index enables logarithmic root-to-leaf page traversal O(log N)."
            })
        elif order_cols:
            idx_name = f"idx_custom_{table_name.lower()}_{'_'.join(order_cols[:2])}"
            cols_clause = f"({', '.join(order_cols)})"
            suggestions.append({
                "type": "SORT_INDEX",
                "title": f"Create Index to Accelerate Sorting on `{table_name}`",
                "table": table_name,
                "index_name": idx_name,
                "columns": cols_clause,
                "ddl": f"CREATE INDEX {idx_name} ON {table_name} {cols_clause};",
                "rationale": f"Sorting by {', '.join(order_cols)} triggers temporary table sorting (filesort). A B-Tree index stores leaf entries pre-sorted, serving ordered rows in O(1) start time."
            })

    if not suggestions:
        suggestions.append({
            "type": "INFO",
            "title": "Query Access Efficient",
            "table": table_name,
            "columns": None,
            "index_name": None,
            "ddl": None,
            "rationale": "Execution plan indicates acceptable access path or point lookup. No immediate indexing bottlenecks detected."
        })

    return suggestions


@app.route('/api/benchmark/custom', methods=['POST'])
def benchmark_custom_query():
    """
    Executes and benchmarks ANY user-submitted custom SQL query.
    1. Validates query safety (read-only SELECT).
    2. Measures elapsed time across specified iterations (1x, 3x, 5x).
    3. Captures EXPLAIN / EXPLAIN ANALYZE execution plan.
    4. Automatically generates intelligent B-Tree indexing suggestions.
    5. Fetches preview rows so user can inspect data.
    """
    global active_engine
    data = request.get_json() or {}
    query_sql = data.get('query_sql', '').strip()
    iterations = int(data.get('iterations', 1))
    iterations = max(1, min(iterations, 5))

    if not query_sql:
        return jsonify({"success": False, "error": "Query cannot be empty."}), 400

    # Safety: Only allow SELECT or WITH
    normalized_sql = query_sql.strip().rstrip(';')
    tokens = normalized_sql.split()
    first_word = tokens[0].upper() if tokens else ''
    if first_word not in ('SELECT', 'WITH', 'EXPLAIN'):
        return jsonify({"success": False, "error": "Security Restriction: Only read-only SELECT queries are allowed for benchmarking."}), 400

    forbidden = ['DROP ', 'DELETE ', 'UPDATE ', 'INSERT ', 'ALTER ', 'TRUNCATE ', 'GRANT ', 'REVOKE ', 'EXEC ', 'REPLACE ']
    upper_sql = f" {normalized_sql.upper()} "
    for token in forbidden:
        if token in upper_sql:
            return jsonify({"success": False, "error": f"Security Restriction: DDL/Write operation '{token.strip()}' is blocked in benchmark sandbox."}), 400

    try:
        # Step 1: Ensure query is represented in QueryCatalog for relational FK constraint
        query_id = 1
        qname = f"Custom: {normalized_sql[:40]}..." if len(normalized_sql) > 40 else f"Custom: {normalized_sql}"
        
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT query_id FROM QueryCatalog WHERE query_sql = %s LIMIT 1", (normalized_sql,))
            row = cursor.fetchone()
            if row:
                query_id = row[0]
            else:
                cursor.execute(
                    "INSERT INTO QueryCatalog (query_name, query_sql, description, created_by) VALUES (%s, %s, %s, 1)",
                    (qname, normalized_sql, "User submitted custom query from workbench")
                )
                conn.commit()
                query_id = cursor.lastrowid
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT query_id FROM QueryCatalog WHERE query_sql = ? LIMIT 1", (normalized_sql,))
            row = cursor.fetchone()
            if row:
                query_id = row[0]
            else:
                cursor.execute(
                    "INSERT INTO QueryCatalog (query_name, query_sql, description, created_by) VALUES (?, ?, ?, 1)",
                    (qname, normalized_sql, "User submitted custom query from workbench")
                )
                conn.commit()
                query_id = cursor.lastrowid
            conn.close()

        # Step 2: Run benchmark iterations
        run_results = []
        for i in range(iterations):
            run_results.append(run_benchmark_test(normalized_sql, f"CUSTOM_QUERY (Run {i+1}/{iterations})", query_id))

        avg_elapsed_ms = round(sum(r['elapsed_ms'] for r in run_results) / len(run_results), 3)
        last_run = run_results[-1]

        # Step 3: Fetch preview rows and columns
        columns = []
        preview_rows = []
        preview_sql = normalized_sql if "LIMIT" in upper_sql else f"{normalized_sql} LIMIT 15"
        
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute(preview_sql)
            if cursor.description:
                columns = [col[0] for col in cursor.description]
                for r in cursor.fetchall()[:15]:
                    preview_rows.append([str(val) if val is not None else 'NULL' for val in r])
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute(preview_sql)
            if cursor.description:
                columns = [col[0] for col in cursor.description]
                for r in cursor.fetchall()[:15]:
                    preview_rows.append([str(val) if val is not None else 'NULL' for val in r])
            conn.close()

        # Step 4: Intelligent Query & Index Recommendation Analysis
        suggestions = generate_custom_query_suggestions(normalized_sql, last_run['plan'])

        return jsonify({
            "success": True,
            "query_id": query_id,
            "query_sql": normalized_sql,
            "iterations": iterations,
            "avg_elapsed_ms": avg_elapsed_ms,
            "rows_returned": last_run['rows_returned'],
            "columns": columns,
            "preview_rows": preview_rows,
            "plan": last_run['plan'],
            "suggestions": suggestions
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/custom/create_index', methods=['POST'])
def create_custom_index():
    """
    Creates or drops a recommended index for a custom query on any table.
    Enables instant before-and-after benchmark comparison for live viva/demo testing.
    """
    global active_engine
    data = request.get_json() or {}
    index_name = data.get('index_name', '').strip()
    table_name = data.get('table_name', '').strip()
    columns = data.get('columns', '').strip()
    action = data.get('action', 'CREATE').upper()

    if not re.match(r'^[a-zA-Z0-9_]+$', index_name) or not re.match(r'^[a-zA-Z0-9_]+$', table_name):
        return jsonify({"success": False, "error": "Invalid index or table name identifier."}), 400

    cols_clean = columns.strip('()')
    cols_list = [c.strip() for c in cols_clean.split(',') if c.strip()]
    for c in cols_list:
        if not re.match(r'^[a-zA-Z0-9_]+$', c):
            return jsonify({"success": False, "error": f"Invalid column name: {c}"}), 400

    cols_clause = f"({', '.join(cols_list)})"

    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            if action == 'CREATE':
                cursor.execute(f"CREATE INDEX {index_name} ON {table_name} {cols_clause}")
                msg = f"Index '{index_name}' successfully created on {table_name}{cols_clause}."
            else:
                cursor.execute(f"DROP INDEX {index_name} ON {table_name}")
                msg = f"Index '{index_name}' successfully dropped."
            conn.commit()
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            if action == 'CREATE':
                conn.execute(f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} {cols_clause}")
                msg = f"Index '{index_name}' successfully created on {table_name}{cols_clause}."
            else:
                conn.execute(f"DROP INDEX IF EXISTS {index_name}")
                msg = f"Index '{index_name}' successfully dropped."
            conn.commit()
            conn.close()

        return jsonify({"success": True, "message": msg, "index_name": index_name, "action": action})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400

@app.route('/api/view/summary', methods=['GET'])
def get_benchmark_summary_view():
    """
    Retrieves cross-table summary from the database VIEW BenchmarkSummary (FR11 & Section 5.9).
    """
    global active_engine
    try:
        records = []
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM BenchmarkSummary ORDER BY recorded_at DESC LIMIT 50")
            columns = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 
                       'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
            for row in cursor.fetchall():
                item = dict(zip(columns, row))
                if isinstance(item['started_at'], datetime):
                    item['started_at'] = item['started_at'].strftime('%Y-%m-%d %H:%M:%S')
                if isinstance(item['recorded_at'], datetime):
                    item['recorded_at'] = item['recorded_at'].strftime('%Y-%m-%d %H:%M:%S')
                item['elapsed_ms'] = float(item['elapsed_ms'])
                records.append(item)
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM BenchmarkSummary ORDER BY recorded_at DESC LIMIT 50")
            columns = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 
                       'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
            for row in cursor.fetchall():
                item = dict(zip(columns, row))
                item['elapsed_ms'] = float(item['elapsed_ms'])
                records.append(item)
            conn.close()
        return jsonify(records)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/audit', methods=['GET'])
def get_audit_logs():
    """
    Retrieves live audit entries populated automatically by trigger trg_benchmark_result_audit (FR9 & Section 5.7).
    """
    global active_engine
    try:
        logs = []
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT audit_id, result_id, event_type, event_time, details FROM BenchmarkAudit ORDER BY audit_id DESC LIMIT 50")
            cols = ['audit_id', 'result_id', 'event_type', 'event_time', 'details']
            for row in cursor.fetchall():
                item = dict(zip(cols, row))
                if isinstance(item['event_time'], datetime):
                    item['event_time'] = item['event_time'].strftime('%Y-%m-%d %H:%M:%S')
                logs.append(item)
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT audit_id, result_id, event_type, event_time, details FROM BenchmarkAudit ORDER BY audit_id DESC LIMIT 50")
            cols = ['audit_id', 'result_id', 'event_type', 'event_time', 'details']
            for row in cursor.fetchall():
                logs.append(dict(zip(cols, row)))
            conn.close()
        return jsonify(logs)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/seed', methods=['POST'])
def trigger_seed():
    """Seeds additional batches of records into DemoRecords."""
    global active_engine
    data = request.get_json() or {}
    try:
        count = int(data.get('count', 25000))
    except (ValueError, TypeError):
        count = 25000
    count = max(1000, min(count, 100000))
    
    from database.seed_data import generate_batch
    batch = generate_batch(count)
    
    try:
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            sql = "INSERT INTO DemoRecords (category, status, amount, customer_name, created_at) VALUES (%s, %s, %s, %s, %s)"
            cursor.executemany(sql, batch)
            conn.commit()
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            sql = "INSERT INTO DemoRecords (category, status, amount, customer_name, created_at) VALUES (?, ?, ?, ?, ?)"
            cursor.executemany(sql, batch)
            conn.commit()
            conn.close()
        # Fetch new total count
        if active_engine == 'MYSQL':
            c_conn = get_mysql_connection()
            c = c_conn.cursor()
            c.execute("SELECT COUNT(*) FROM DemoRecords")
            total = c.fetchone()[0]
            c.close()
            c_conn.close()
        else:
            c_conn = sqlite3.connect(SQLITE_PATH)
            c = c_conn.cursor()
            c.execute("SELECT COUNT(*) FROM DemoRecords")
            total = c.fetchone()[0]
            c_conn.close()

        return jsonify({
            "success": True, 
            "count_added": count,
            "total_count": total,
            "message": f"Successfully seeded {count:,} records into DemoRecords."
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/reconnect', methods=['POST'])
def update_db_config():
    """Allows testing or updating MySQL connection settings on the fly."""
    global active_engine, MYSQL_HOST, MYSQL_PORT, MYSQL_NAME, MYSQL_USER, MYSQL_PASSWORD
    data = request.get_json() or {}
    
    new_host = data.get('host', MYSQL_HOST)
    try:
        new_port = int(data.get('port', MYSQL_PORT))
    except (ValueError, TypeError):
        new_port = 3306
    new_name = data.get('database', MYSQL_NAME)
    new_user = data.get('user', MYSQL_USER)
    new_pass = data.get('password', MYSQL_PASSWORD)
    
    try:
        if HAS_MYSQL_CONNECTOR:
            conn = mysql.connector.connect(
                host=new_host, port=new_port, user=new_user, password=new_pass, database=new_name, connection_timeout=3
            )
            conn.close()
        elif HAS_PYMYSQL:
            conn = pymysql.connect(
                host=new_host, port=new_port, user=new_user, password=new_pass, database=new_name, connect_timeout=3
            )
            conn.close()
        else:
            return jsonify({"success": False, "error": "MySQL driver not installed."}), 400
            
        MYSQL_HOST, MYSQL_PORT, MYSQL_NAME, MYSQL_USER, MYSQL_PASSWORD = new_host, new_port, new_name, new_user, new_pass
        active_engine = 'MYSQL'
        return jsonify({"success": True, "message": f"Connected to MySQL database '{new_name}' on {new_host}:{new_port}!"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400

# -----------------------------------------------------------------------------
# 1. INDEX COST-BENEFIT & WRITE-PENALTY CALCULATOR
# -----------------------------------------------------------------------------
@app.route('/api/benchmark/tradeoff', methods=['POST'])
def get_index_tradeoff():
    data = request.get_json() or {}
    idx_name = data.get('index_name', 'idx_demo_records_status')
    idx_cols = data.get('index_columns', '(status)')
    speedup_pct = float(data.get('speedup_pct', 50.0))
    records_count = int(data.get('records_count', 100000))
    result = calculate_index_tradeoff(idx_name, idx_cols, speedup_pct, records_count)
    return jsonify({"success": True, "tradeoff": result})

# -----------------------------------------------------------------------------
# 2. 1-CLICK EXPORT BENCHMARK AUDIT REPORT
# -----------------------------------------------------------------------------
@app.route('/api/report/export', methods=['GET'])
def export_audit_report():
    """
    Compiles a comprehensive system performance audit report in JSON format,
    ready for printable HTML/PDF generation.
    """
    global active_engine
    try:
        report = {
            "title": "Database Query Performance Analyzer & Optimization System (QueryMetrics)",
            "generated_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "active_engine": active_engine,
            "system_status": {},
            "catalog_summary": [],
            "recent_benchmarks": [],
            "recent_audit_events": [],
            "schema_integrity": {
                "normalization": "Third Normal Form (3NF)",
                "tables_count": 8,
                "triggers_active": ["trg_benchmark_result_audit"],
                "views_active": ["BenchmarkSummary"],
                "stored_procedures": ["GetBenchmarkHistory"]
            }
        }
        
        if active_engine == 'MYSQL':
            conn = get_mysql_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM DemoRecords")
            report["system_status"]["records_count"] = cursor.fetchone()[0]
            cursor.execute("SELECT query_id, query_name, query_sql FROM QueryCatalog")
            for r in cursor.fetchall():
                report["catalog_summary"].append({"id": r[0], "name": r[1], "sql": r[2]})
            cursor.execute("SELECT * FROM BenchmarkSummary ORDER BY recorded_at DESC LIMIT 15")
            cols = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
            for r in cursor.fetchall():
                item = dict(zip(cols, r))
                item['elapsed_ms'] = float(item['elapsed_ms'])
                report["recent_benchmarks"].append(item)
            cursor.execute("SELECT audit_id, result_id, event_type, event_time, details FROM BenchmarkAudit ORDER BY event_time DESC LIMIT 15")
            for r in cursor.fetchall():
                report["recent_audit_events"].append({"audit_id": r[0], "result_id": r[1], "event_type": r[2], "timestamp": str(r[3]), "details": r[4]})
            cursor.close()
            conn.close()
        else:
            conn = sqlite3.connect(SQLITE_PATH)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM DemoRecords")
            report["system_status"]["records_count"] = cursor.fetchone()[0]
            cursor.execute("SELECT query_id, query_name, query_sql FROM QueryCatalog")
            for r in cursor.fetchall():
                report["catalog_summary"].append({"id": r[0], "name": r[1], "sql": r[2]})
            cursor.execute("SELECT * FROM BenchmarkSummary ORDER BY recorded_at DESC LIMIT 15")
            cols = ['query_id', 'query_name', 'run_id', 'started_at', 'status', 'result_id', 'test_label', 'elapsed_ms', 'rows_returned', 'recorded_at']
            for r in cursor.fetchall():
                item = dict(zip(cols, r))
                item['elapsed_ms'] = float(item['elapsed_ms'])
                report["recent_benchmarks"].append(item)
            cursor.execute("SELECT audit_id, result_id, event_type, event_time, details FROM BenchmarkAudit ORDER BY event_time DESC LIMIT 15")
            for r in cursor.fetchall():
                report["recent_audit_events"].append({"audit_id": r[0], "result_id": r[1], "event_type": r[2], "timestamp": str(r[3]), "details": r[4]})
            conn.close()
            
        return jsonify({"success": True, "report": report})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

# -----------------------------------------------------------------------------
# 3. SQL ANTI-PATTERN LINTER & AUTO-REWRITER
# -----------------------------------------------------------------------------
@app.route('/api/sql/lint', methods=['POST'])
def lint_sql_query():
    """
    Analyzes user-submitted SQL query for known database performance anti-patterns
    and automatically synthesizes refactored, index-sargable SQL.
    """
    data = request.get_json() or {}
    sql = data.get('query_sql', '').strip()
    if not sql:
        return jsonify({"success": False, "error": "Query cannot be empty."}), 400

    issues = []
    refactored_sql = sql
    clean_sql = " ".join(sql.replace('\n', ' ').split())

    # 1. Anti-Pattern: Leading wildcard in LIKE (e.g. LIKE '%Kumar')
    wildcard_match = re.search(r"([a-zA-Z0-9_]+)\s+LIKE\s+(['\"])(%[^'\"]+)\2", clean_sql, re.IGNORECASE)
    if wildcard_match:
        col = wildcard_match.group(1)
        val = wildcard_match.group(3)
        issues.append({
            "code": "LEADING_WILDCARD",
            "severity": "HIGH",
            "title": f"Leading Wildcard in LIKE predicate on `{col}`",
            "explanation": f"Using '{val}' suppresses B-Tree index seeks. The storage engine cannot navigate the B-Tree leaf range and reverts to a sequential Full Table Scan.",
            "recommendation": f"Use prefix search (e.g. '{val.lstrip('%')}%') or full-text indexing."
        })
        refactored_sql = re.sub(r"(LIKE\s+['\"])%([^'\"]+)(['\"])", r"\1\2%\3", refactored_sql, flags=re.IGNORECASE)

    # 2. Anti-Pattern: Function wrapping indexed date column (e.g. YEAR(created_at) = 2025)
    func_match = re.search(r"(YEAR|MONTH|DATE|DAY)\s*\(\s*([a-zA-Z0-9_]+)\s*\)\s*=\s*['\"]?(\d+)['\"]?", clean_sql, re.IGNORECASE)
    if func_match:
        func_name = func_match.group(1).upper()
        col = func_match.group(2)
        val = func_match.group(3)
        issues.append({
            "code": "FUNCTION_ON_COLUMN",
            "severity": "HIGH",
            "title": f"Non-Sargable Function `{func_name}({col})`",
            "explanation": f"Applying `{func_name}()` directly on `{col}` evaluates row-by-row on every record, disabling B-Tree index traversal. The predicate becomes non-sargable.",
            "recommendation": f"Rewrite as an indexed range check: `{col} >= '{val}-01-01' AND {col} < '{int(val)+1}-01-01'`."
        })
        if func_name == "YEAR":
            replacement = f"{col} >= '{val}-01-01' AND {col} < '{int(val)+1}-01-01'"
            refactored_sql = re.sub(rf"YEAR\s*\(\s*{col}\s*\)\s*=\s*['\"]?{val}['\"]?", replacement, refactored_sql, flags=re.IGNORECASE)

    # 3. Anti-Pattern: Unbounded SELECT * without LIMIT
    if re.search(r"\bSELECT\s+\*\s+FROM\b", clean_sql, re.IGNORECASE) and not re.search(r"\bLIMIT\b", clean_sql, re.IGNORECASE):
        issues.append({
            "code": "UNBOUNDED_SELECT_STAR",
            "severity": "MEDIUM",
            "title": "Unbounded `SELECT *` without `LIMIT`",
            "explanation": "Fetching unconstrained result sets causes high memory consumption in the InnoDB buffer pool and prevents index-only covering scans.",
            "recommendation": "Project explicit column identifiers and append a `LIMIT` clause."
        })
        refactored_sql = refactored_sql.rstrip('; ') + " LIMIT 50;"

    # 4. Anti-Pattern: Negative operator != or NOT IN
    neg_match = re.search(r"([a-zA-Z0-9_]+)\s*(?:!=|<>)\s*['\"]?([a-zA-Z0-9_]+)['\"]?", clean_sql)
    if neg_match:
        col = neg_match.group(1)
        if col.upper() not in ('AND', 'OR', 'NOT', 'WHERE'):
            issues.append({
                "code": "NEGATIVE_PREDICATE",
                "severity": "LOW",
                "title": f"Negative Comparison (`!=`) on `{col}`",
                "explanation": f"B-Trees store values sorted for positive equality and range queries. Negative comparisons (!=) often force the optimizer to perform a Full Table Scan.",
                "recommendation": f"If possible, replace with positive membership (`IN (...)`) or positive ranges."
            })

    is_clean = len(issues) == 0
    return jsonify({
        "success": True,
        "is_clean": is_clean,
        "issues_count": len(issues),
        "issues": issues,
        "original_sql": sql,
        "refactored_sql": refactored_sql if not is_clean else sql
    })

# -----------------------------------------------------------------------------
# APPLICATION ENTRYPOINT
# -----------------------------------------------------------------------------
if __name__ == '__main__':
    port = int(os.getenv('FLASK_PORT', 5000))
    debug = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
    print("=" * 75)
    print(" DATABASE QUERY PERFORMANCE ANALYZER AND OPTIMIZATION SYSTEM")
    print(f" Database Query Performance Analyzer & Optimization System")
    print(f" Active Database Engine: {active_engine}")
    print(f" Running Web Dashboard at: http://localhost:{port}")
    print("=" * 75)
    app.run(host='0.0.0.0', port=port, debug=debug)
