CREATE TABLE IF NOT EXISTS pipeline_runs(
    run_id UUID PRIMARY KEY,
    parent_run_id UUID REFERENCES pipeline_runs(run_id),
    run_type VARCHAR(20) NOT NULL CHECK (run_type in ('FULL', 'EXTRACT_ONLY', 'TRANSFORM_ONLY')),
    status VARCHAR(10) NOT NULL CHECK (status in ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED')),
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ,
    records_received INTEGER NOT NULL DEFAULT 0,
    raw_rows_inserted INTEGER NOT NULL DEFAULT 0,
    records_transformed INTEGER NOT NULL DEFAULT 0,
    records_upserted INTEGER NOT NULL DEFAULT 0,
    records_rejected INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT
);


CREATE TABLE IF NOT EXISTS raw_job_postings(
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    extraction_run_id UUID NOT NULL REFERENCES pipeline_runs(run_id),
    source VARCHAR(50) NOT NULL,
    source_job_id VARCHAR(255),
    extracted_at TIMESTAMPTZ NOT NULL,
    raw_payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_run_id ON raw_job_postings(extraction_run_id);


CREATE TABLE IF NOT EXISTS stg_job_postings(
    source VARCHAR(50) NOT NULL,
    job_id VARCHAR(255) NOT NULL,
    job_title VARCHAR(255) NOT NULL,
    company_name VARCHAR,
    location VARCHAR,
    employment_type VARCHAR,
    salary_min NUMERIC,
    salary_max NUMERIC,
    salary_currency VARCHAR(10),
    posted_date TIMESTAMPTZ,
    job_url TEXT,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    last_processed_at TIMESTAMPTZ NOT NULL,
    last_raw_id BIGINT NOT NULL REFERENCES raw_job_postings(id),
    last_processed_run_id UUID NOT NULL REFERENCES pipeline_runs(run_id),
    PRIMARY KEY(source, job_id),
    CHECK (salary_min <= salary_max)
);

CREATE TABLE IF NOT EXISTS pipeline_errors(
    error_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES pipeline_runs(run_id),
    raw_id BIGINT REFERENCES raw_job_postings(id),
    stage VARCHAR(20) NOT NULL CHECK(stage IN ('EXTRACT', 'LOAD_RAW', 'TRANSFORM','LOAD_STAGING')),
    error_code VARCHAR(50),
    error_message TEXT NOT NULL,
    retryable BOOLEAN NOT NULL DEFAULT FALSE,
    occurred_at TIMESTAMPTZ NOT NULL
);