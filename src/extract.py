import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.config import API_PARAMS, API_URL, RAW_DATA_DIR

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def fetch_job_offers(url: str = API_URL, params: dict | None = None) -> list[dict]:
    """Pobiera listę ofert pracy z publicznego API."""
    query_params = params if params is not None else API_PARAMS
    logger.info("Pobieranie ofert z %s (parametry: %s)", url, query_params)

    with httpx.Client(timeout=20.0) as client:
        response = client.get(url, params=query_params)
        response.raise_for_status()
        payload = response.json()

    jobs = payload.get("jobs", [])
    logger.info("Pobrano %d ofert pracy.", len(jobs))
    return jobs


def save_raw_offers(jobs: list[dict], output_dir: Path = RAW_DATA_DIR) -> Path:
    """Zapisuje surowe oferty do pliku JSON z sygnaturą czasową UTC."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_path = output_dir / f"remotive_jobs_{timestamp}.json"

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(jobs, file, ensure_ascii=False, indent=2)

    logger.info("Zapisano surowe dane w: %s", file_path)
    return file_path


def run_extract() -> Path:
    jobs = fetch_job_offers()
    return save_raw_offers(jobs)


if __name__ == "__main__":
    run_extract()
