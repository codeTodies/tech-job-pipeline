import uuid
from unittest.mock import MagicMock

import pytest
from psycopg2.extras import RealDictCursor

from src import extract, main
from tests.integration.helper import make_valid_payload, seed_extraction_run, seed_raw_job

pytestmark = pytest.mark.integration

def seed_run_with_age(conn, status: str, age_minutes: int) -> str:
    run_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO pipeline_runs (run_id, run_type, status, start_time)
            VALUES (%s, 'EXTRACT_ONLY', %s, NOW() - make_interval(mins => %s))
            """,
            (run_id, status, age_minutes),
        )
    conn.commit()
    return run_id
def test_cleanup_orphaned_run_only_marks_stale_running_runs(db_conn):
    stale_run = seed_run_with_age(db_conn, status="RUNNING", age_minutes=90)
    fresh_run = seed_run_with_age(db_conn, status="RUNNING", age_minutes=10)
    done_run = seed_run_with_age(db_conn, status="SUCCESS", age_minutes=120)

    cleanup_orphan = main.cleanup_orphaned_runs(db_conn, timeout_minutes=60)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT run_id, status, end_time, error_summary FROM pipeline_runs;"
        )
        rows_by_id = {row["run_id"]: row for row in cur.fetchall()}

    assert cleanup_orphan == 1

    assert rows_by_id[stale_run]["status"] == "FAILED"
    assert rows_by_id[stale_run]["end_time"] is not None
    assert rows_by_id[stale_run]["error_summary"] is not None

    assert rows_by_id[fresh_run]["status"] == "RUNNING"
    assert rows_by_id[fresh_run]["end_time"] is None

    assert rows_by_id[done_run]["status"] == "SUCCESS"
    assert rows_by_id[done_run]["error_summary"] is None

def test_run_pipeline_full_mode_loads_raw_and_staging(db_conn, monkeypatch):
    sample_job = make_valid_payload()
    mock_fetch = MagicMock(return_value=[sample_job])
    monkeypatch.setattr(extract, "fetch_jobs", mock_fetch)
    result = main.run_pipeline(db_conn, mode="FULL", query="data engineer", num_pages=1)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings")
        staging_rows = cur.fetchall()
        cur.execute("SELECT * FROM raw_job_postings")
        raw_rows = cur.fetchall()
        cur.execute("SELECT * FROM pipeline_runs")
        run_rows  = {row["run_id"]: row for row in cur.fetchall()}
    mock_fetch.assert_called_once_with("data engineer", 1)
    assert result['mode'] == 'FULL'
    assert result['orphan_cleaned'] == 0
    assert len(staging_rows) == 1
    assert staging_rows[0]['last_processed_run_id'] == result['transform_run_id']
    assert len(raw_rows) == 1
    assert raw_rows[0]['extraction_run_id'] == result['extraction_run_id']
    assert len(run_rows) == 2
    extract_run = run_rows[result['extraction_run_id']]
    transform_run = run_rows[result['transform_run_id']]
    assert extract_run['run_type'] == "EXTRACT_ONLY"
    assert extract_run['status'] == "SUCCESS"
    assert extract_run['raw_rows_inserted'] == 1
    assert transform_run['run_type'] == "TRANSFORM_ONLY"
    assert transform_run['status'] == "SUCCESS"
    assert transform_run["records_upserted"] == 1
    assert transform_run['parent_run_id'] == result['extraction_run_id']

def test_run_pipeline_transform_only_reprocess_without_calling_api(db_conn, monkeypatch):
    extraction_run_id = seed_extraction_run(db_conn)
    seed_raw_job(db_conn, extraction_run_id= extraction_run_id, payload=make_valid_payload())
    mock_fetch = MagicMock(side_effect=AssertionError("API must not be called"))
    monkeypatch.setattr(extract, "fetch_jobs", mock_fetch)
    result = main.run_pipeline(db_conn, mode="TRANSFORM_ONLY", reprocess_run_id=extraction_run_id)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings")
        staging_rows = cur.fetchall()
    mock_fetch.assert_not_called()
    assert result["extraction_run_id"] == extraction_run_id
    assert result["transform_run_id"] is not None
    assert len(staging_rows) == 1
    assert staging_rows[0]['last_processed_run_id'] == result['transform_run_id']
    