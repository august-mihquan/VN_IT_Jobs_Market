# AGENT.md — Engineering Rules & Human-in-the-Loop Contract

## 1. Project Identity
- **Project:** Vietnam IT Job Market Data Pipeline (End-to-End Medallion ELT + Analytics Dashboard + Secure AI Text-to-SQL)
- **Owner:** Võ Minh Quân (Solo Data Engineer + AI Coding Agent)
- **Timeline:** 14 Days × 2 hours/day (28 hours total)
- **Tech Stack:** Python 3.10+, PostgreSQL 16 (Docker), dbt-core (`dbt-postgres`), Apache Airflow (`LocalExecutor`), Docker Compose, GitHub Actions, Streamlit, Gemini API Free Tier (`gemini-2.5-flash` via `google-genai`), `sqlglot`, `pytest`, `ruff`.

## 2. Responsibility Matrix (Human-in-the-Loop)
### AI Coding Agent Owns (Acceleration)
- Boilerplate scaffolding: `Dockerfile`, `docker-compose.yml`, GitHub Actions CI, `pyproject.toml`.
- Ingestion scripts with retry/exponential backoff, structured logging, and Fail Gracefully guards.
- `pytest` unit test suites (salary parsing edge cases, SQL Guardrails injection tests, HTTP 429 mocks).
- Initial `dbt` `schema.yml` docs and Plotly/Streamlit UI boilerplate.

### Project Owner Owns (Architecture & Verification)
- Final approval of Star Schema keys, `bridge_job_skills`, `job_fingerprint` dedupe rules, and SCD Type 2 tracked columns.
- Review of all Silver/Gold SQL business logic (IT filtering, salary normalization, skill canonicalization).
- Hands-on verification of Idempotency (3x DAG re-run), PostgreSQL Read-Only RBAC enforcement, and live Airflow runs.
- Authoring **Engineering Decisions & Trade-offs** and **Data Caveats** in `README.md`.

## 3. Non-Negotiable Engineering Guardrails
1. **No Secrets in Git:** Never hardcode credentials or `GEMINI_API_KEY`. Always read from `.env` (gitignored); keep `.env.example` updated.
2. **No Large Raw Files in Git:** `Dataset/*.csv` (~114 MB) stays local and gitignored.
3. **Immutable Bronze:** Never mutate or delete historical raw payloads in schema `bronze`. Always include `source_name`, `ingested_at` (UTC), `batch_id`, and `row_hash`.
4. **Idempotency First:** Every ingestion loader and dbt model must produce identical Gold row counts when re-run multiple times for the same `batch_date`.
5. **Fail Gracefully:** If a daily crawl returns 0 rows, fails schema checks, or hits rate-limit/block (403/429/CAPTCHA), log clearly and abort the crawl branch **without overwriting or emptying Silver/Gold**. Never attempt to bypass CAPTCHAs or anti-bot walls.
6. **Defense-in-Depth for AI Text-to-SQL:**
   - Layer 1: Prompt context injected strictly from Gold DDL + dbt `schema.yml`.
   - Layer 2: `sqlglot` AST + regex validation allowing **only a single `SELECT` on schema `gold`**, auto-enforcing `LIMIT 100`.
   - Layer 3: PostgreSQL `readonly_ai` role (`SELECT` only on `gold`, `INSERT` only on `audit.audit_query_logs`, `statement_timeout = '5s'`).

## 4. Known Real-Data Pitfalls (Verified from Local CSVs)
1. **`VietJobs.csv` (48,092 rows, 18 cols):**
   - Missing `company`, `job_url`, `posted_date` -> map to sentinel `company_key = md5('UNKNOWN')` and `posted_date_key = 19000101` (never fabricate dates).
   - Negotiable salary is encoded as `0.0 triệu` (`salary_min = 0, salary_max = 0`) -> convert `<= 0` to `NULL` and set `is_negotiable = TRUE`.
   - Category `công_nghệ_thông_tin_kỹ_thuật_số` (1,906 rows) contains non-IT noise (e.g., Sales, Photo Editor) -> apply 2-step IT whitelist/blacklist filter in Silver.
   - Already has `technical_skills` populated on 1,804/1,906 IT rows -> reuse + canonicalize via dbt seed instead of re-extracting with LLM.
2. **`job_descriptions.csv` (3,101 rows, 11 cols):**
   - Pure IT (TopCV, LinkedIn, ITViec) with pre-extracted `it_role_type`, `main_programming_languages`, `key_technologies`, `city`.
   - Missing `salary` and `posted_date` -> treat salary as `NULL`/`is_negotiable = TRUE` (unless reliably parsed) and document transparently in Data Caveats.

## 5. Code Style & Naming Conventions
- **Python:** Formatted & linted with `ruff` (line length 100, Python 3.10+ type hints).
- **SQL / dbt:**
  - `stg_<source>` (views in `silver`)
  - `int_<entity>_<step>` (tables/views in `silver`)
  - `fact_<entity>`, `dim_<entity>`, `bridge_<a_b>` (tables in `gold`)
  - `snp_<entity>` (dbt snapshots in `gold`)
- **All timestamps in UTC (`TIMESTAMPTZ`).**
