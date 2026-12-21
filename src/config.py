import os

from dotenv import load_dotenv

load_dotenv()

def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value or not value.strip():
        raise ValueError(f"Missing required env: {name}")
    return value.strip()


HOST = os.getenv('POSTGRES_HOST', "localhost")
PORT = int(os.getenv('POSTGRES_PORT', "5432"))
USER = get_required_env('POSTGRES_USER')
PASSWORD = get_required_env('POSTGRES_PASSWORD')
DB = get_required_env('POSTGRES_DB')
J_SEARCH_API_KEY = get_required_env('JSEARCH_API_KEY')