import requests

from src import config
from src.retry import api_retry

BASE_URL= "https://jsearch.p.rapidapi.com/search-v2"

@api_retry
def fetch_jobs(query: str, num_pages: int = 1) -> list[dict]:
    header = {
        "x-rapidapi-key": config.J_SEARCH_API_KEY,
        'x-rapidapi-host': "jsearch.p.rapidapi.com"
    }
    params = {
        "query": query,
        "num_pages": num_pages
    }
    try:
        response = requests.get(
            BASE_URL,
            params = params,
            headers = header,
            timeout=45
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") or {}
        return data.get("jobs") or []
    except requests.exceptions.RequestException as e:
        print(f"Exception request: {e}")
        raise

if __name__ == "__main__":
    jobs = fetch_jobs("data engineer", num_pages=1)
    number_of_jobs = len(jobs)
    print(f'Number of jobs: {number_of_jobs}')
    if number_of_jobs > 0:
        print(jobs[0].get("job_title"))
    else:
        print('do not have any jobs')