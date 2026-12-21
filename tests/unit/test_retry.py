import pytest
import requests

from src import retry


def make_http_error(status_code: int) -> requests.exceptions.HTTPError:
    resp = requests.Response()
    resp.status_code = status_code
    return requests.exceptions.HTTPError(f"HTTP {status_code}", response=resp)

@pytest.mark.parametrize("exc", [requests.exceptions.Timeout(), 
                                 requests.exceptions.ReadTimeout(), 
                                 requests.exceptions.ConnectionError(),])
def test_is_retryable_error_timeout_and_connection_error(exc):
    assert retry.is_retryable_error(exc) is True

@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
def test_is_retryable_error_status_code_true(status_code):
    assert retry.is_retryable_error(make_http_error(status_code)) is True

@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
def test_is_retryable_error_status_code_false(status_code):
    assert retry.is_retryable_error(make_http_error(status_code)) is False


def test_is_retryable_error_no_retry():
    assert retry.is_retryable_error(requests.exceptions.HTTPError("no response", response=None)) is False
    assert retry.is_retryable_error(ValueError("bad value")) is False