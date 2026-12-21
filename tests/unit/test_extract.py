from unittest.mock import MagicMock

import pytest
import requests

from src import extract


def make_error_response(status_code: int) -> MagicMock:
    resp = requests.Response()
    resp.status_code = status_code
    mock_resp = MagicMock()
    mock_resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
        f"HTTP {status_code}", response=resp
    )
    return mock_resp


def make_ok_response(payload: dict) -> MagicMock:
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = payload
    return mock_resp

@pytest.mark.parametrize("status_code", [400, 401, 403])
def test_fetch_job_fail_fast_no_retry(status_code, monkeypatch):
    monkeypatch.setattr(extract.fetch_jobs.retry, "sleep", lambda _: None)
    mock_get = MagicMock(return_value=make_error_response(status_code))
    monkeypatch.setattr(extract.requests, "get", mock_get)
    with pytest.raises(requests.exceptions.HTTPError):
        extract.fetch_jobs("data engineer", num_pages=1)

    assert mock_get.call_count == 1

@pytest.mark.parametrize("status_code", [429, 503])
def test_fetch_job_retries_3_times(status_code, monkeypatch):
    monkeypatch.setattr(extract.fetch_jobs.retry, "sleep", lambda _: None)
    mock_get = MagicMock(return_value=make_error_response(status_code))
    monkeypatch.setattr(extract.requests, "get", mock_get)
    with pytest.raises(requests.exceptions.HTTPError):
        extract.fetch_jobs("data engineer", num_pages=1)

    assert mock_get.call_count == 3


@pytest.mark.parametrize("status_code", [429, 503])
def test_fetch_jobs_recovers_after_retries(status_code, monkeypatch):
    monkeypatch.setattr(extract.fetch_jobs.retry, "sleep", lambda _: None)
    mock_get = MagicMock(
        side_effect=[
            make_error_response(status_code),
            make_error_response(status_code),
            make_ok_response({"data": {"jobs": [{"job_id": "1"}]}}),
        ]
    )
    monkeypatch.setattr(extract.requests, "get", mock_get)

    result = extract.fetch_jobs("data engineer", num_pages=1)

    assert result == [{"job_id": "1"}]
    assert mock_get.call_count == 3

@pytest.mark.parametrize("payload, expected", 
                         [({"data": {"jobs": [{"job_id": "1"}]}}, [{"job_id": "1"}]), 
                          ({"data": None}, []), 
                          ({}, [])])
def test_fetch_job_returns_expected_jobs(payload, expected, monkeypatch):
    monkeypatch.setattr(extract.fetch_jobs.retry, "sleep", lambda _: None)
    mock_get = MagicMock(return_value=make_ok_response(payload))
    monkeypatch.setattr(extract.requests, "get", mock_get)
    result = extract.fetch_jobs("data engineer", num_pages=1)

    assert result == expected

    assert mock_get.call_count == 1