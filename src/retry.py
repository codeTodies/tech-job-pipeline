import requests
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential_jitter


def is_retryable_error(exc):
    if isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    elif isinstance(exc, requests.exceptions.HTTPError):
        if exc.response is not None:
            if exc.response.status_code == 429 or exc.response.status_code >= 500:
                return True
    return False

def log_retry(retry_state):
    attempt = retry_state.attempt_number
    exc = retry_state.outcome.exception()
    sleep_time = retry_state.next_action.sleep
    print(
        f"[RETRY] Attempt {attempt} failed ({type(exc).__name__} :{exc}). "
        f"Retrying in {sleep_time:.1f}s..."
    )

api_retry = retry(retry=retry_if_exception(is_retryable_error), 
                  stop=stop_after_attempt(3), 
                  wait=wait_exponential_jitter(multiplier=2, max=16), 
                  reraise=True, 
                  before_sleep=log_retry)

if __name__ == "__main__":
    counts = {"temp": 0, "fixed": 0}
    @api_retry
    def stimulate_error_temp():
        counts['temp'] += 1
        raise requests.exceptions.ReadTimeout("test timeout")

    @api_retry
    def stimulate_fixed_error():
        counts['fixed'] += 1
        resp = requests.Response()
        resp.status_code = 401
        raise requests.exceptions.HTTPError('test 401', response=resp)
    for name, fn in [("temp", stimulate_error_temp), ("fixed", stimulate_fixed_error)]:
        try:
            fn()
        except Exception as e:
            print(f"{name}: {type(e).__name__} | attempt = {counts[name]}")
