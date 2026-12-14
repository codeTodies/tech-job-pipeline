import uuid
from src import database
from src import extract
from psycopg2.extras import Json


def start_run(conn, run_type: str = "EXTRACT_ONLY", status = "RUNNING") -> str:
    run_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO pipeline_runs(run_id, run_type, status, start_time)
                        VALUES(%s,%s,%s, NOW())""", (run_id, run_type, status))
        conn.commit()
    return run_id

def insert_raw_jobs(conn, run_id: str, source: str, jobs: list[dict]) ->int :
    with conn.cursor() as cur:
        try:
            inserted = 0
            for job in jobs:
                json_job = Json(job)
                cur.execute("""INSERT INTO raw_job_postings(extraction_run_id, source, source_job_id,extracted_at, raw_payload)
                               VALUES(%s, %s, %s,NOW(), %s)""", (run_id, source, job.get("job_id"),json_job))
                inserted = inserted + 1
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return inserted

def finish_run(conn, run_id: str, status: str, records_received: int = 0, raw_rows_inserted: int = 0, error_summary: str | None = None):
    with conn.cursor() as cur:
        cur.execute("""UPDATE pipeline_runs
                       SET status = %s,
                           records_received = %s,
                           raw_rows_inserted = %s,
                           end_time = NOW(),
                           error_summary = %s
                        WHERE run_id = %s""", (status, records_received, raw_rows_inserted, error_summary, run_id))
    conn.commit()

def run_raw_load(query: str,num_pages: int = 1):
    conn = database.get_connection()
    record_received = 0
    raw_rows_inserted = 0
    try:
        run_id = start_run(conn)
        try:
            jobs = extract.fetch_jobs(query, num_pages)
            record_received = len(jobs)
            raw_rows_inserted = insert_raw_jobs(conn, run_id, "jsearch", jobs)
            finish_run(conn, run_id, "SUCCESS", record_received, raw_rows_inserted)
        except Exception as e:
            finish_run(conn, run_id, "FAILED", record_received, raw_rows_inserted, f"{type(e).__name__}: {e}")
            raise
    finally:
        conn.close()

if __name__ == "__main__":
    run_raw_load("data engineer", 1)