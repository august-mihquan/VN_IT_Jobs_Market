"""Day 1 Verification Script: Verify PostgreSQL schemas, RBAC Read-Only enforcement, and Audit Log."""

from __future__ import annotations

import os
import sys

import psycopg
from dotenv import load_dotenv


def get_conn(user: str, password: str) -> psycopg.Connection:
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "vn_it_jobs"),
        user=user,
        password=password,
        autocommit=True,
    )


def main() -> int:
    load_dotenv()
    admin_user = os.getenv("POSTGRES_USER", "etl_admin")
    admin_pwd = os.getenv("POSTGRES_PASSWORD", "")
    ro_user = os.getenv("POSTGRES_READONLY_USER", "readonly_ai")
    ro_pwd = os.getenv("POSTGRES_READONLY_PASSWORD", "")

    if not admin_pwd or not ro_pwd:
        print("[FAIL] Missing POSTGRES_PASSWORD or POSTGRES_READONLY_PASSWORD in .env")
        return 1

    print("1) Checking admin connection & 4 schemas...")
    with get_conn(admin_user, admin_pwd) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name IN ('bronze', 'silver', 'gold', 'audit')
            ORDER BY schema_name;
            """
        )
        schemas = [r[0] for r in cur.fetchall()]
        assert schemas == ["audit", "bronze", "gold", "silver"], f"Missing schemas: {schemas}"
        print(f"   [OK] Schemas verified: {schemas}")

        # Create temporary smoke-test table in gold to verify DEFAULT PRIVILEGES
        cur.execute("CREATE TABLE IF NOT EXISTS gold._day1_smoke (id INT PRIMARY KEY, label TEXT);")
        cur.execute("INSERT INTO gold._day1_smoke VALUES (1, 'ok') ON CONFLICT DO NOTHING;")

    print("2) Checking readonly_ai permissions (SELECT gold, BLOCK write/bronze, ALLOW audit INSERT)...")
    with get_conn(ro_user, ro_pwd) as conn, conn.cursor() as cur:
        # Must succeed: SELECT on gold
        cur.execute("SELECT id, label FROM gold._day1_smoke;")
        row = cur.fetchone()
        assert row == (1, "ok"), f"Unexpected gold row: {row}"
        print("   [OK] readonly_ai can SELECT from gold.*")

        # Must fail: DELETE on gold
        try:
            cur.execute("DELETE FROM gold._day1_smoke;")
            print("   [FAIL] readonly_ai was able to DELETE from gold!")
            return 1
        except psycopg.errors.InsufficientPrivilege:
            print("   [OK] readonly_ai BLOCKED from DELETE on gold.*")

        # Must fail: DROP on gold
        try:
            cur.execute("DROP TABLE gold._day1_smoke;")
            print("   [FAIL] readonly_ai was able to DROP gold table!")
            return 1
        except psycopg.errors.InsufficientPrivilege:
            print("   [OK] readonly_ai BLOCKED from DROP on gold.*")

        # Must fail: access bronze schema
        try:
            cur.execute("CREATE TABLE bronze._illegal (id INT);")
            print("   [FAIL] readonly_ai was able to write to bronze!")
            return 1
        except psycopg.errors.InsufficientPrivilege:
            print("   [OK] readonly_ai BLOCKED from bronze schema")

        # Must succeed: INSERT audit log
        cur.execute(
            """
            INSERT INTO audit.audit_query_logs
                (session_id, user_question, generated_sql, guardrail_status, exec_time_ms, row_count)
            VALUES ('day1-smoke', 'RBAC verification', 'SELECT 1', 'PASSED', 1, 1);
            """
        )
        print("   [OK] readonly_ai can INSERT into audit.audit_query_logs")

        # Check statement_timeout
        cur.execute("SHOW statement_timeout;")
        timeout = cur.fetchone()[0]
        assert timeout == "5s", f"Expected statement_timeout=5s, got {timeout}"
        print(f"   [OK] statement_timeout enforced at DB role level: {timeout}")

    # Clean up smoke table & smoke audit row
    with get_conn(admin_user, admin_pwd) as conn, conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS gold._day1_smoke;")
        cur.execute("DELETE FROM audit.audit_query_logs WHERE session_id = 'day1-smoke';")

    print("\n[SUCCESS] Day 1 PostgreSQL + Medallion Schemas + Read-Only RBAC verified 100%!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
