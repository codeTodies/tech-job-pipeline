from datetime import datetime, timezone
import psycopg2
from psycopg2.extras import RealDictCursor
import pytest

from src import transform
from tests.integration.helper import seed_extraction_run, seed_raw_job

pytestmark = pytest.mark.integration

def make_valid_payload(**overrides) -> dict:
    payload = {
        "job_id": "job-001",
        "job_title": "Data Engineer",
        "employer_name": "Acme Corp",
        "job_city": "Ho Chi Minh City",
        "job_country": "VN",
        "job_employment_type": "FULLTIME",
        "job_min_salary": 2000,
        "job_max_salary": 3000,
        "job_salary_currency": "USD",
        "job_posted_at_datetime_utc": "2026-12-13T08:00:00Z",
        "job_apply_link": "https://example.com/jobs/1",
    }
    payload.update(overrides)
    return payload

def test_transform_idempotency_rerun_does_not_duplicate(db_conn):
    t1 = datetime(2026, 12, 13, 8, 0, 0,tzinfo=timezone.utc)
    extraction_run_id = seed_extraction_run(db_conn)
    raw_id = seed_raw_job(
        db_conn,
        extraction_run_id=extraction_run_id,
        payload=make_valid_payload(),
        source_job_id="job-001",
        extracted_at=t1,
    )
    run_1 = transform.run_transform(db_conn, extraction_run_id)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings;")
        first_rows = cur.fetchall()
    assert len(first_rows) == 1
    first_seen_at_initial = first_rows[0]["first_seen_at"]
    run_2 = transform.run_transform(db_conn, extraction_run_id)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings;")
        second_rows = cur.fetchall()
    assert run_2 != run_1
    assert len(second_rows) == 1
    assert second_rows[0]["first_seen_at"] == first_seen_at_initial
    assert second_rows[0]["last_seen_at"] == t1
    assert second_rows[0]['last_raw_id'] == raw_id
    assert second_rows[0]["last_processed_run_id"] == run_2

def test_older_snapshot_does_not_overwrite_newer_staging(db_conn):
    t_old = datetime(2026, 12, 13, 8, 0, 0,tzinfo=timezone.utc)
    t_new = datetime(2026, 12, 13, 10, 0, 0,tzinfo=timezone.utc)

    extraction_run_new = seed_extraction_run(db_conn)
    payload_new = make_valid_payload(job_title="Senior DE", job_min_salary=3000, job_max_salary=4000)
    raw_id_new = seed_raw_job(db_conn, extraction_run_id=extraction_run_new,payload=payload_new,extracted_at=t_new)
    t_run_new = transform.run_transform(db_conn, extraction_run_new)

    extraction_run_old = seed_extraction_run(db_conn)
    payload_old = make_valid_payload(job_title="Junior DE", job_min_salary=1000, job_max_salary=1500)
    seed_raw_job(db_conn, extraction_run_id=extraction_run_old,payload=payload_old,extracted_at=t_old)
    t_run_old = transform.run_transform(db_conn, extraction_run_old)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings")
        staging_rows = cur.fetchall()

        cur.execute("SELECT * FROM pipeline_runs WHERE run_id=%s", (t_run_old,))
        old_run_meta = cur.fetchone()
    assert len(staging_rows) == 1
    assert staging_rows[0]["last_seen_at"] == t_new
    assert staging_rows[0]['job_title'] == 'Senior DE'
    assert old_run_meta["status"] == "SUCCESS"
    assert staging_rows[0]['salary_min'] == 3000
    assert staging_rows[0]['salary_max'] == 4000
    assert staging_rows[0]['last_raw_id'] == raw_id_new
    assert staging_rows[0]['last_processed_run_id'] == t_run_new
    assert old_run_meta['records_received'] == 1
    assert old_run_meta['records_transformed'] == 1
    assert old_run_meta['records_upserted'] == 0

def test_transform_partial_error_preserves_raw_data(db_conn):
    extraction_run_id = seed_extraction_run(db_conn)
    seed_raw_job(db_conn,extraction_run_id=extraction_run_id, source_job_id="job-ok", payload=make_valid_payload(job_id="job-ok"))
    bad_raw_id = seed_raw_job(db_conn,extraction_run_id=extraction_run_id, source_job_id="job-bad", payload=make_valid_payload(job_id="job-bad", job_min_salary=5000, job_max_salary=2000))
    t_run_id = transform.run_transform(db_conn, extraction_run_id)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings")
        staging_rows = cur.fetchall()
        cur.execute("SELECT * FROM raw_job_postings ORDER BY id")
        raw_rows = cur.fetchall()
        cur.execute("SELECT * FROM pipeline_errors")
        error_rows = cur.fetchall()
        cur.execute("SELECT * FROM pipeline_runs WHERE run_id = %s", (t_run_id,))
        run_rows = cur.fetchall()
    assert len(staging_rows) == 1
    assert staging_rows[0]["job_id"] == "job-ok"
    assert len(raw_rows) == 2
    assert raw_rows[1]['raw_payload']['job_min_salary'] == 5000
    assert len(error_rows) == 1
    assert error_rows[0]['raw_id'] == bad_raw_id
    assert error_rows[0]["run_id"] == t_run_id
    assert error_rows[0]["stage"] == "TRANSFORM"
    assert error_rows[0]["error_code"] == "INVALID_SALARY_RANGE"
    assert len(run_rows) == 1
    assert run_rows[0]['status'] == "PARTIAL"
    assert run_rows[0]['records_received'] == 2
    assert run_rows[0]['records_transformed'] == 1
    assert run_rows[0]['records_upserted'] == 1
    assert run_rows[0]['records_rejected'] == 1

def fake_insert_errors(conn, error_records):
    raise psycopg2.DatabaseError('Simulated DB failure')

def test_transform_rolls_back_staging_and_marks_run_failed_on_db_error(db_conn, monkeypatch):
    monkeypatch.setattr(transform, "insert_pipeline_errors", fake_insert_errors)
    extraction_run_id = seed_extraction_run(db_conn)
    seed_raw_job(db_conn, extraction_run_id=extraction_run_id,payload=make_valid_payload(job_id='job-001'))
    with pytest.raises(psycopg2.DatabaseError):
        transform.run_transform(db_conn, extraction_run_id)
    with db_conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM stg_job_postings")
        staging_rows = cur.fetchall()
        cur.execute("SELECT * FROM raw_job_postings ORDER BY id")
        raw_rows = cur.fetchall()
        cur.execute("SELECT * FROM pipeline_runs WHERE run_type=%s", ("TRANSFORM_ONLY",))
        run_rows = cur.fetchall()
    assert len(staging_rows) == 0
    assert len(raw_rows) == 1
    assert raw_rows[0]['raw_payload']['job_id'] == 'job-001'
    assert len(run_rows) == 1
    assert run_rows[0]['status'] == 'FAILED'
    assert run_rows[0]["end_time"] is not None
    assert run_rows[0]['error_summary'] == 'Simulated DB failure'