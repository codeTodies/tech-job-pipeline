import uuid
from datetime import datetime, timezone
from psycopg2.extras import Json

def seed_extraction_run(conn, status="SUCCESS")->str:
    run_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        seed_run = """
    INSERT INTO pipeline_runs (run_id, run_type, status, start_time)
    VALUES (%s, 'EXTRACT_ONLY', %s, NOW());
"""
        cur.execute(seed_run, (run_id, status))
    conn.commit()
    return run_id

def seed_raw_job(conn, extraction_run_id, payload, source="jsearch", source_job_id="job-001", extracted_at=None)->int:
    if extracted_at is None:
        extracted_at = datetime.now(timezone.utc)
    with conn.cursor() as cur:
        raw_job = """
    INSERT INTO raw_job_postings (extraction_run_id, source, source_job_id, extracted_at, raw_payload)
    VALUES (%s, %s, %s, %s, %s)
    RETURNING id;
"""
        cur.execute(raw_job, (extraction_run_id, source, source_job_id, extracted_at, Json(payload)))
        raw_id = cur.fetchone()[0]
    conn.commit()
    return raw_id