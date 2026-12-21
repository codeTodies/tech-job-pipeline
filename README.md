# Tech Job ELT Pipeline

![CI](https://github.com/codeTodies/tech-job-pipeline/actions/workflows/ci.yml/badge.svg?branch=master)
![Python](https://img.shields.io/badge/Python-3.14-blue.svg)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791.svg)
![Linting: Ruff](https://img.shields.io/badge/linter-ruff-D7FF64.svg)

A PostgreSQL-based ELT data pipeline built with Python that extracts tech job postings from the JSearch API (RapidAPI), persists immutable raw JSONB snapshots, transforms and deduplicates records into a staging table, and tracks run-level metadata and row-level data quality errors.

## Architecture & Data Flow

```mermaid
flowchart LR
    API["JSearch API (RapidAPI)"] --> EXT["src/extract.py\n(tenacity retry)"]
    EXT --> RAWLOAD["src/load_raw.py"]
    RAWLOAD --> RAW[("raw_job_postings\n(JSONB snapshots)")]
    RAW --> TRF["src/transform.py\n(validate, deduplicate, upsert)"]
    TRF --> STG[("stg_job_postings\n(cleaned staging)")]
    TRF --> ERR[("pipeline_errors\n(quarantined rows)")]
    RAWLOAD --> RUNS[("pipeline_runs\n(run lineage & status)")]
    TRF --> RUNS
```

## Key Engineering Features

- **Resilient API Extraction (`src/extract.py`, `src/retry.py`):** Uses `tenacity` to retry transient failures (`429`, `5xx`, timeouts, and connection errors) while failing fast on non-retryable client errors (`400`, `401`, `403`, `404`).
- **Immutable Raw Layer & Reprocessing:** Stores raw API responses in `raw_job_postings` (`JSONB`) linked by `extraction_run_id`, allowing `TRANSFORM_ONLY` reprocessing from historical snapshots without consuming API quota.
- **Idempotent Staging UPSERT:** Deduplicates incoming batches by keeping the latest snapshot (`extracted_at`, `raw_id`) and prevents older snapshots from overwriting newer records in `stg_job_postings`.
- **Row-Level Error Quarantine:** Isolates malformed records (missing required fields, invalid salary formats/ranges, invalid posted dates) into `pipeline_errors` while committing valid records and recording `PARTIAL` run status.
- **Orphaned Run Recovery (`src/main.py`):** Automatically marks stale `RUNNING` entries in `pipeline_runs` as `FAILED` after a configurable timeout (`--orphan-timeout-minutes`) before starting a new execution.
- **Fail-Fast CLI Validation:** Validates flag combinations, integer bounds, and UUID formats in `parse_args` before opening a database connection.

## Database Schema

Initialized via `sql/init.sql`:

| Table | Role |
| :--- | :--- |
| `pipeline_runs` | Tracks execution metadata (`run_id`, `run_type`, `status`, timestamps, row counters, and error summaries). |
| `raw_job_postings` | Append-only storage of raw API JSONB payloads tied to `extraction_run_id`. |
| `stg_job_postings` | Cleaned, deduplicated job postings updated via idempotent UPSERT with `last_processed_run_id` lineage. |
| `pipeline_errors` | Quarantine log capturing row-level validation failures and error codes without aborting valid rows. |

## Quickstart

### Prerequisites

- Python 3.14+
- Docker & Docker Compose
- RapidAPI key with access to the JSearch API

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/codeTodies/tech-job-pipeline.git
cd tech-job-pipeline
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
# Edit .env with your PostgreSQL credentials and JSEARCH_API_KEY
```

### 3. Start PostgreSQL & Initialize Schema

```bash
docker compose up -d
```

On first startup, the `postgres:16-alpine` container automatically initializes all 4 tables in `POSTGRES_DB` by executing `sql/init.sql` mounted at `/docker-entrypoint-initdb.d`.

## CLI Usage

Run the pipeline through `src/main.py`:

```bash
# Show all CLI flags and defaults
python -m src.main --help

# 1. Full ELT run (extract from API + transform into staging)
python -m src.main --mode FULL --query "data engineer" --num-pages 1

# 2. Extract only (store raw JSONB snapshot without transforming)
python -m src.main --mode EXTRACT_ONLY --query "data engineer" --num-pages 2

# 3. Reprocess an existing extraction run without calling the API
python -m src.main --mode TRANSFORM_ONLY --reprocess-run-id <EXTRACTION_RUN_UUID>

# Custom stale-run cleanup threshold (in minutes)
python -m src.main --mode FULL --orphan-timeout-minutes 30
```

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--mode` | `FULL` | Execution mode: `FULL`, `EXTRACT_ONLY`, or `TRANSFORM_ONLY`. |
| `--query` | `data engineer` | Job search query string. |
| `--num-pages` | `1` | Number of API pages to fetch (must be >= 1). |
| `--reprocess-run-id` | `None` | Existing extraction run UUID (required for `TRANSFORM_ONLY`, disallowed otherwise). |
| `--orphan-timeout-minutes` | `60` | Minutes before a stuck `RUNNING` run is marked `FAILED` (must be >= 1). |

## Testing & CI

The test suite contains **99 automated tests** separated by `pytest` markers (`pytest.ini`):

- **Unit tests (92 tests):** Cover retry classification, API extraction mocking, salary/date parsing, record transformation, deduplication, and CLI argument validation. No database required.
- **Integration tests (7 tests):** Run against an isolated PostgreSQL test database (`tech_jobs_test`) to verify idempotency, snapshot ordering, partial error quarantine, transactional rollback, orphaned run cleanup, and end-to-end orchestration (`extract.fetch_jobs` mocked).

```bash
# Run unit tests only (same command executed in GitHub Actions CI)
pytest -m "not integration" -v

# One-time setup for the isolated PostgreSQL test database
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "CREATE DATABASE tech_jobs_test;"'
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d tech_jobs_test' < sql/init.sql

# Run integration tests (7 tests against tech_jobs_test)
pytest -m integration -v

# Run the full test suite (99 tests)
pytest -v

# Run Ruff linter
ruff check .
```

GitHub Actions (`.github/workflows/ci.yml`) automatically runs `ruff check .` and `pytest -m "not integration" -v` on every push and pull request targeting `main` or `master`.

## Project Structure

```text
tech-job-pipeline/
├── .github/workflows/
│   └── ci.yml                       # GitHub Actions: Ruff lint + 92 unit tests
├── sql/
│   └── init.sql                     # PostgreSQL DDL for 4 pipeline tables
├── src/
│   ├── config.py                    # Environment variable loading & validation
│   ├── database.py                  # PostgreSQL connection management
│   ├── extract.py                   # JSearch API client
│   ├── retry.py                     # Retryable vs. fail-fast error rules
│   ├── load_raw.py                  # Raw JSONB persistence & extraction run tracking
│   ├── transform.py                 # Cleaning, deduplication, UPSERT, error quarantine
│   └── main.py                      # CLI orchestrator & orphaned run cleanup
├── tests/
│   ├── unit/
│   │   ├── test_extract.py
│   │   ├── test_main_cli.py
│   │   ├── test_retry.py
│   │   └── test_transform.py
│   └── integration/
│       ├── conftest.py              # Isolated tech_jobs_test DB fixtures
│       ├── helper.py                # Seed helpers for integration tests
│       ├── test_main_integration.py
│       └── test_transform_integration.py
├── .env.example                     # Template for required environment variables
├── docker-compose.yml               # Local PostgreSQL service definition
├── pytest.ini                       # Pytest pythonpath & integration marker config
├── requirements.txt                 # Pinned Python dependencies
└── ruff.toml                        # Ruff linter configuration
```