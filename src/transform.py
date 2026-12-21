import math
import uuid
from datetime import datetime, timezone

from psycopg2.extras import RealDictCursor, execute_values


def clean_text(value):
    if value is None:
        return None
    cleaned = str(value).strip()
    if cleaned:
        return cleaned
    else:
        return None


def parse_salary(value):
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, ("INVALID_SALARY_FORMAT", f"Boolean is not a valid salary: {value!r}")
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None, None

    try:
        num = float(value)
    except (ValueError, TypeError):
        return None, ("INVALID_SALARY_FORMAT", f"Cannot parse salary value: {value!r}")

    if not math.isfinite(num):
        return None, ("INVALID_SALARY_VALUE", f"Salary must be finite: {num}")
    if num < 0:
        return None, ("INVALID_SALARY_VALUE", f"Salary cannot be negative: {num}")

    return num, None

def parse_posted_date(value):
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, ("INVALID_POSTED_DATE", f"Expected ISO string, got {type(value).__name__}: {value!r}")

    cleaned = value.strip()
    if not cleaned:
        return None, None

    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None, ("INVALID_POSTED_DATE", f"Cannot parse posted_date: {value!r}")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    return dt, None


def transform_record(raw_row, run_id):
    payload = raw_row.get("raw_payload")
    if not isinstance(payload,dict):
        return None, ("INVALID_PAYLOAD", "raw_payload must be a JSON object")

    source = clean_text(raw_row.get('source'))
    job_id = clean_text(raw_row.get('source_job_id')) or clean_text(payload.get("job_id"))
    job_title = clean_text(payload.get('job_title'))

    for field_name, val in (("source", source), ("job_id", job_id), ("job_title", job_title)):
        if val is None:
            return None, ("MISSING_REQUIRED_FIELD",f"Missing required field: {field_name}")

    salary_min, err = parse_salary(payload.get('job_min_salary'))
    if err is not None:
        return None, err

    salary_max, err = parse_salary(payload.get('job_max_salary'))
    if err is not None:
        return None, err

    if salary_min is not None and salary_max is not None and salary_min > salary_max:
        return None, ("INVALID_SALARY_RANGE", f"salary min: {salary_min} exceeds salary max: {salary_max}")

    posted_date, err = parse_posted_date(payload.get("job_posted_at_datetime_utc"))
    if err is not None:
        return None, err
    location_parts = [clean_text(payload.get("job_city")), clean_text(payload.get("job_country"))]
    location = ", ".join(p for p in location_parts if p) or None

    company_name = clean_text(payload.get("employer_name"))
    employment_type = clean_text(payload.get("job_employment_type"))
    salary_currency = clean_text(payload.get("job_salary_currency"))
    job_url = clean_text(payload.get("job_apply_link"))
    cleaned_record = {
        "source": source,
        "job_id": job_id,
        "job_title": job_title,
        "company_name": company_name,
        "location": location,
        "employment_type": employment_type,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "posted_date": posted_date,
        "job_url": job_url,
        "extracted_at": raw_row.get("extracted_at"),
        "last_raw_id": raw_row.get("id"),
        "last_processed_run_id": run_id,
    }
    return cleaned_record, None

def fetch_raw_records(conn, extraction_run_id):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT id, source, source_job_id, extracted_at, raw_payload
                       FROM raw_job_postings
                       WHERE extraction_run_id = %s
                       ORDER BY id""", (extraction_run_id,))
        return cur.fetchall()

def upsert_staging_jobs(conn, clean_records):
    if not clean_records:
        return 0

    sql = """
        INSERT INTO stg_job_postings (
            source, job_id, job_title, company_name, location,
            employment_type, salary_min, salary_max, salary_currency,
            posted_date, job_url, first_seen_at, last_seen_at,
            last_processed_at, last_raw_id, last_processed_run_id
        ) VALUES %s
        ON CONFLICT (source, job_id) DO UPDATE SET
            job_title = EXCLUDED.job_title,
            company_name = COALESCE(EXCLUDED.company_name, stg_job_postings.company_name),
            location = COALESCE(EXCLUDED.location, stg_job_postings.location),
            employment_type = COALESCE(EXCLUDED.employment_type, stg_job_postings.employment_type),
            salary_min = CASE
                WHEN EXCLUDED.salary_min IS NOT NULL OR EXCLUDED.salary_max IS NOT NULL
                THEN EXCLUDED.salary_min
                ELSE stg_job_postings.salary_min
            END,
            salary_max = CASE
                WHEN EXCLUDED.salary_min IS NOT NULL OR EXCLUDED.salary_max IS NOT NULL
                THEN EXCLUDED.salary_max
                ELSE stg_job_postings.salary_max
            END,
            salary_currency = CASE
                WHEN EXCLUDED.salary_min IS NOT NULL OR EXCLUDED.salary_max IS NOT NULL
                THEN EXCLUDED.salary_currency
                ELSE stg_job_postings.salary_currency
            END,
            posted_date = COALESCE(EXCLUDED.posted_date, stg_job_postings.posted_date),
            job_url = COALESCE(EXCLUDED.job_url, stg_job_postings.job_url),
            last_seen_at = EXCLUDED.last_seen_at,
            last_processed_at = NOW(),
            last_raw_id = EXCLUDED.last_raw_id,
            last_processed_run_id = EXCLUDED.last_processed_run_id
        WHERE EXCLUDED.last_seen_at >= stg_job_postings.last_seen_at
        RETURNING 1;
    """

    template = """(
        %(source)s, %(job_id)s, %(job_title)s, %(company_name)s, %(location)s,
        %(employment_type)s, %(salary_min)s, %(salary_max)s, %(salary_currency)s,
        %(posted_date)s, %(job_url)s, %(extracted_at)s, %(extracted_at)s,
        NOW(), %(last_raw_id)s, %(last_processed_run_id)s
    )"""

    with conn.cursor() as cur:
        affected_rows = execute_values(
            cur, sql, clean_records, template=template, fetch=True
        )
    return len(affected_rows)

def deduplicate_records(clean_records):
    deduped = {}
    for rec in clean_records:
        key = (rec["source"], rec["job_id"])
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = rec
        else:
            new_rank = (rec["extracted_at"], rec["last_raw_id"])
            old_rank = (existing["extracted_at"], existing["last_raw_id"])
            if new_rank >= old_rank:
                deduped[key] = rec
    return list(deduped.values())

def insert_pipeline_errors(conn, error_records):
    if not error_records:
        return 0
    sql = """INSERT INTO pipeline_errors (
                run_id, raw_id, stage, error_code, error_message, retryable, occurred_at
            ) VALUES %s
            RETURNING 1"""
    template = """(%(run_id)s, %(raw_id)s, %(stage)s, %(error_code)s, %(error_message)s, %(retryable)s, NOW())"""
    with conn.cursor() as cur:
        affected_rows = execute_values(cur, sql, error_records, template=template, fetch=True)
    return len(affected_rows)

def create_transform_run(conn, extraction_run_id):
    run_id = str(uuid.uuid4())
    sql = """
        INSERT INTO pipeline_runs (
            run_id, parent_run_id, run_type, status, start_time
        ) VALUES (%s, %s, 'TRANSFORM_ONLY', 'RUNNING', NOW());
    """
    with conn.cursor() as cur:
        cur.execute(sql, (run_id, extraction_run_id))
    return run_id


def finish_transform_run(
    conn,
    run_id,
    status,
    records_received=0,
    records_transformed=0,
    records_upserted=0,
    records_rejected=0,
    error_summary=None,
):
    sql = """
        UPDATE pipeline_runs
        SET status = %s,
            end_time = NOW(),
            records_received = %s,
            records_transformed = %s,
            records_upserted = %s,
            records_rejected = %s,
            error_summary = %s
        WHERE run_id = %s;
    """
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                status,
                records_received,
                records_transformed,
                records_upserted,
                records_rejected,
                error_summary,
                run_id,
            ),
        )


def run_transform(conn, extraction_run_id):
    transform_run_id = create_transform_run(conn, extraction_run_id)
    conn.commit()

    try:
        raw_records = fetch_raw_records(conn, extraction_run_id)
        clean_records = []
        error_records = []

        for raw_row in raw_records:
            cleaned, error = transform_record(raw_row, transform_run_id)
            if error:
                error_code, error_message = error
                error_records.append({
                    "run_id": transform_run_id,
                    "raw_id": raw_row["id"],
                    "stage": "TRANSFORM",
                    "error_code": error_code,
                    "error_message": error_message,
                    "retryable": False,
                })
            else:
                clean_records.append(cleaned)

        deduped_records = deduplicate_records(clean_records)
        upserted_count = upsert_staging_jobs(conn, deduped_records)
        insert_pipeline_errors(conn, error_records)

        status = "PARTIAL" if error_records else "SUCCESS"
        finish_transform_run(
            conn,
            run_id=transform_run_id,
            status=status,
            records_received=len(raw_records),
            records_transformed=len(clean_records),
            records_upserted=upserted_count,
            records_rejected=len(error_records),
        )
        conn.commit()
        return transform_run_id

    except Exception as exc:
        try:
            conn.rollback()
            finish_transform_run(
                conn,
                run_id=transform_run_id,
                status="FAILED",
                error_summary=str(exc),
            )
            conn.commit() 
        except Exception as cleanup_exc: 
            print(f"[ERROR] Failed to mark run {transform_run_id} as FAILED: {cleanup_exc}")
        raise

if __name__ == "__main__":
    import argparse

    from src.database import get_connection
    parser = argparse.ArgumentParser(
        description="Transform raw job postings for a given extraction run."
    )
    parser.add_argument("extraction_run_id", type=uuid.UUID, help="UUID of the extraction run in pipeline_runs")
    args = parser.parse_args()
    extraction_run_id = str(args.extraction_run_id)
    with get_connection() as conn:
        run_id = run_transform(conn, extraction_run_id)
        print(f"Transform completed: {run_id}")