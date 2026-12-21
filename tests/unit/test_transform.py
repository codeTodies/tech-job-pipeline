import uuid
from datetime import datetime, timezone

import pytest

from src import transform


# TEST TRANSFORM HELPER
@pytest.mark.parametrize("raw_value, expected", [("100000", 100000.0), 
                                                 ("20000.50", 20000.50),
                                                 (" 12000 ", 12000.0), 
                                                 ("0", 0.0), 
                                                 (25000, 25000.0), 
                                                 (20000.5, 20000.5), 
                                                 (0,0.0)])
def test_parse_salary_valid(raw_value, expected):
    value, err = transform.parse_salary(raw_value)
    assert value == expected
    assert err is None

@pytest.mark.parametrize("raw_value", ["", "   ", None])
def test_parse_salary_empty_return_none(raw_value):
    value, err = transform.parse_salary(raw_value)

    assert value is None
    assert err is None

@pytest.mark.parametrize("raw_value", ["abc", True, False, "30000,50", []])
def test_parse_salary_invalid_format(raw_value):
    value, err = transform.parse_salary(raw_value)

    assert value is None
    assert err[0] == "INVALID_SALARY_FORMAT"


@pytest.mark.parametrize("raw_value", ["nan", "inf", "-inf", float("nan"), float("inf"), -20000, "-5000"])
def test_parse_salary_invalid_value(raw_value):
    value, err = transform.parse_salary(raw_value)

    assert value is None
    assert err[0] == "INVALID_SALARY_VALUE"


@pytest.mark.parametrize("raw_value", ["2026-12-13T08:52:28Z", 
                                       "2026-12-13T08:52:28", 
                                       "  2026-12-13T08:52:28  ", 
                                       " 2026-12-13T08:52:28Z  ", 
                                       "2026-12-13T15:52:28+07:00"])
def test_parse_posted_date_valid(raw_value):
    value, err = transform.parse_posted_date(raw_value)

    assert value == datetime(2026,12,13,8,52,28, tzinfo=timezone.utc)
    assert value.tzinfo == timezone.utc
    assert err is None

@pytest.mark.parametrize("raw_value", ["", "   ", None])
def test_parse_posted_date_empty_return_none(raw_value):
    value, err = transform.parse_posted_date(raw_value)
    
    assert value is None
    assert err is None

@pytest.mark.parametrize("raw_value", ["12345", "-5000", 11245, "18-12-2026", "18/12/2026", "not-a-date", False, []])
def test_parse_posted_date_invalid_format(raw_value):
    value, err = transform.parse_posted_date(raw_value)
    
    assert value is None
    assert err[0] == "INVALID_POSTED_DATE"


# TEST TRANSFORM RECORD
def make_raw_row(payload_overrides=None, **row_overrides):
    row = {
        "id": 1,
        "source": "jsearch",
        "source_job_id": "job-001",
        "extracted_at": datetime(2026, 12, 13, 8, 52, 28, tzinfo=timezone.utc),
        "raw_payload": {
            "job_id": "payload-job-001",
            "job_title": "Data Engineer",
            "employer_name": "Acme Corp",
            "job_city": "Ho Chi Minh City",
            "job_country": "VN",
            "job_employment_type": "FULLTIME",
            "job_min_salary": 1000,
            "job_max_salary": 2000,
            "job_salary_currency": "USD",
            "job_posted_at_datetime_utc": "2026-12-13T08:52:28Z",
            "job_apply_link": "https://example.com/jobs/1",
        },
    }
    if payload_overrides:
        row["raw_payload"].update(payload_overrides)
    row.update(row_overrides)
    return row


def test_transform_record_valid():
    run_id = str(uuid.uuid4())
    raw_row = make_raw_row()

    cleaned_row, err = transform.transform_record(raw_row, run_id)

    assert cleaned_row['company_name'] == "Acme Corp"
    assert cleaned_row['location'] == "Ho Chi Minh City, VN"
    assert cleaned_row['salary_min'] == 1000
    assert cleaned_row['salary_max'] == 2000
    assert cleaned_row['job_url'] == "https://example.com/jobs/1"
    assert cleaned_row['last_raw_id'] == 1
    assert cleaned_row['last_processed_run_id'] == run_id
    assert cleaned_row['job_id'] == 'job-001'
    assert err is None

def test_transform_record_fallback_job_id():
    run_id = str(uuid.uuid4())
    raw_row = make_raw_row(source_job_id=None)
    cleaned_row, err = transform.transform_record(raw_row,run_id)

    assert cleaned_row is not None
    assert err is None
    assert cleaned_row['job_id'] == "payload-job-001"

@pytest.mark.parametrize("payload_overrides", [{"job_id": "payload-job-001",
                                                "job_title": "Data Engineer",
                                                "employer_name": None, 
                                                "job_city": None,
                                                "job_country": None,
                                                "job_employment_type": None,
                                                "job_min_salary": None,
                                                "job_max_salary": None,
                                                "job_salary_currency": None,
                                                "job_posted_at_datetime_utc": None,
                                                "job_apply_link": None},
                                                {"job_id": "payload-job-001",
                                                "job_title": "Data Engineer"}])
def test_transform_record_optional_null(payload_overrides):
    raw_row = make_raw_row(raw_payload=payload_overrides)
    run_id = str(uuid.uuid4())
    cleaned_record, err = transform.transform_record(raw_row, run_id)

    for field in (
    "company_name", "location", "employment_type",
    "salary_min", "salary_max", "salary_currency",
    "posted_date", "job_url",
):
        assert cleaned_record[field] is None
    assert err is None


@pytest.mark.parametrize(
    "row_overrides, payload_overrides",
    [
        ({"source": None}, None),
        ({"source_job_id": None}, {"job_id": None}),
        ({}, {"job_title": "   "}),
    ],
)
def test_transform_record_missing_required_fields(row_overrides, payload_overrides):
    run_id = str(uuid.uuid4())
    raw_row = make_raw_row(payload_overrides=payload_overrides, **row_overrides)

    cleaned_row, err = transform.transform_record(raw_row, run_id)

    assert cleaned_row is None
    assert err is not None
    assert err[0] == "MISSING_REQUIRED_FIELD"


@pytest.mark.parametrize("bad_payload", [None, ["not", "a", "dict"], "raw-string"])
def test_transform_record_invalid_payload(bad_payload):
    run_id = str(uuid.uuid4())
    raw_row = make_raw_row(raw_payload=bad_payload)
    cleaned_row, err = transform.transform_record(raw_row, run_id)

    assert cleaned_row is None
    assert err is not None
    assert err[0] == "INVALID_PAYLOAD"


@pytest.mark.parametrize("payload_overrides, expected_code", 
                         [({"job_min_salary": "abc"}, "INVALID_SALARY_FORMAT"), 
                          ({"job_max_salary": True}, "INVALID_SALARY_FORMAT"),
                          ({"job_min_salary": -100}, "INVALID_SALARY_VALUE"),
                          ({"job_min_salary": 3000, "job_max_salary": 2000}, "INVALID_SALARY_RANGE"),
                          ({"job_posted_at_datetime_utc": "not-a-date"}, "INVALID_POSTED_DATE")])
def test_transform_record_invalid_format(payload_overrides, expected_code):
    run_id = str(uuid.uuid4())
    raw_row = make_raw_row(payload_overrides=payload_overrides)

    cleaned_row, err = transform.transform_record(raw_row, run_id)
    assert cleaned_row is None
    assert err is not None
    assert err[0] == expected_code

# TEST FOR DEDUPLICATE_RECORDS
def make_clean_record(**overrides):
    record = {
        "source": "jsearch",
        "job_id": "job-001",
        "job_title": "Data Engineer",
        "extracted_at": datetime(2026, 12, 13, 8, 52, 28, tzinfo=timezone.utc),
        "last_raw_id": 1,
    }
    record.update(overrides)
    return record

@pytest.mark.parametrize(
    "reverse_order",
    [False, True]
)
def test_deduplicate_records_keeps_latest_extracted_at(reverse_order):
    old_rec = make_clean_record(
        job_title="Old Title",
        extracted_at=datetime(2026, 12, 13, 8, 0, 0, tzinfo=timezone.utc),
        last_raw_id=10,
    )
    new_rec = make_clean_record(
        job_title="New Title",
        extracted_at=datetime(2026, 12, 13, 9, 0, 0, tzinfo=timezone.utc),
        last_raw_id=2,
    )
    records = [new_rec, old_rec] if reverse_order else [old_rec, new_rec]

    result = transform.deduplicate_records(records)

    assert len(result) == 1
    assert result[0]["job_title"] == "New Title"
    assert result[0]["last_raw_id"] == 2


@pytest.mark.parametrize(
    "reverse_order",
    [False, True]
)
def test_deduplicate_records_keeps_latest_raw_id(reverse_order):
    old_rec = make_clean_record(
        job_title="Old Title",
        extracted_at=datetime(2026, 12, 13, 8, 0, 0, tzinfo=timezone.utc),
        last_raw_id=2,
    )
    new_rec = make_clean_record(
        job_title="New Title",
        extracted_at=datetime(2026, 12, 13, 8, 0, 0, tzinfo=timezone.utc),
        last_raw_id=10,
    )
    records = [new_rec, old_rec] if reverse_order else [old_rec, new_rec]

    result = transform.deduplicate_records(records)

    assert len(result) == 1
    assert result[0]["job_title"] == "New Title"
    assert result[0]["last_raw_id"] == 10


def test_deduplicate_records_keeps_distinct_keys():
    rec1 = make_clean_record(
        source="jsearch",
        job_id="job-001",
        last_raw_id=1,
    )
    rec2 = make_clean_record(
        source="jsearch",
        job_id="job-002",
        last_raw_id=2,
    )

    rec3 = make_clean_record(
        source="linkedin",
        job_id="job-001",
        last_raw_id=3,
    )
    records = [rec1, rec2, rec3]

    result = transform.deduplicate_records(records)

    assert len(result) == 3
    keys = {(r["source"], r["job_id"]) for r in result}
    assert keys == {
        ("jsearch", "job-001"),
        ("jsearch", "job-002"),
        ("linkedin", "job-001"),
    }