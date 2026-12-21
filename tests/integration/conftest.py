import os

import psycopg2
import pytest

from src import config

TEST_DB = os.getenv("POSTGRES_TEST_DB", "tech_jobs_test")

TRUNCATE_ALL_SQL = """
    TRUNCATE TABLE pipeline_errors, stg_job_postings, raw_job_postings, pipeline_runs
    RESTART IDENTITY CASCADE;
"""

@pytest.fixture
def db_conn():
    if TEST_DB == config.DB:
        raise RuntimeError(f"Refusing to run integration tests against dev DB: {config.DB}")

    conn = psycopg2.connect(
        database=TEST_DB,
        user=config.USER,
        password=config.PASSWORD,
        host=config.HOST,
        port=config.PORT
    )

    assert conn.info.dbname == TEST_DB
    assert conn.info.dbname != config.DB

    with conn.cursor() as cur:
        cur.execute(TRUNCATE_ALL_SQL)
    conn.commit()

    try:
        yield conn
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(TRUNCATE_ALL_SQL)
        conn.commit()
        conn.close()


