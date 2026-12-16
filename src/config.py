import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

RAW_DATA_DIR = BASE_DIR / "data" / "raw"
RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"
REMOTIVE_API_PARAMS = {"category": "software-dev", "limit": 100}

JUSTJOIN_API_URL = "https://justjoin.it/api/candidate-api/offers"

HTTP_TIMEOUT = 20.0
HTTP_MAX_RETRIES = 3
HTTP_BACKOFF_FACTOR = 1.0
DEFAULT_HTTP_HEADERS = {
    "User-Agent": "it-market-etl/1.0",
    "Accept": "application/json",
}

POSTGRES_USER = os.getenv("POSTGRES_USER", "etl_user")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "etl_secret_password")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
POSTGRES_DB = os.getenv("POSTGRES_DB", "it_market")

DATABASE_URL = (
    f"postgresql+psycopg://{POSTGRES_USER}:{POSTGRES_PASSWORD}"
    f"@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
)
