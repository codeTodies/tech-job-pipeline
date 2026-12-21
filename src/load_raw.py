import uuid

from psycopg2.extras import Json

from src import database, extract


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

def finish_run(conn, 
               run_id: str, 
               status: str, 
               records_received: int = 0, 
               raw_rows_inserted: int = 0, 
               error_summary: str | None = None):
    with conn.cursor() as cur:
        cur.execute("""UPDATE pipeline_runs
                       SET status = %s,
                           records_received = %s,
                           raw_rows_inserted = %s,
                           end_time = NOW(),
                           error_summary = %s
                        WHERE run_id = %s""", (status, records_received, raw_rows_inserted, error_summary, run_id))
    conn.commit()

def run_raw_load(conn, query: str,num_pages: int = 1, source: str = "jsearch") -> str:
    records_received = 0
    raw_rows_inserted = 0
    run_id = start_run(conn)
    try:
        jobs = extract.fetch_jobs(query, num_pages)
        records_received = len(jobs)
        raw_rows_inserted = insert_raw_jobs(conn, run_id, source, jobs)
        finish_run(conn, run_id, "SUCCESS", records_received, raw_rows_inserted)
        return run_id
    except Exception as exc:
        try:
            conn.rollback()
            finish_run(conn, run_id, "FAILED", records_received, raw_rows_inserted, f"{type(exc).__name__}: {exc}")
        except Exception as cleanup_exc:
            print(f"[ERROR] Failed to mark run {run_id} as FAILED: {cleanup_exc}")
        raise

if __name__ == "__main__":
    conn = database.get_connection()
    try:
        run_raw_load(conn, "data engineer", 1)
    finally: 
        conn.close()