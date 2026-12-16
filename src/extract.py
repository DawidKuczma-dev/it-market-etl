import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from src.config import (
    JOBICY_API_PARAMS,
    JOBICY_API_URL,
    JUSTJOIN_API_URL,
    RAW_DATA_DIR,
    REMOTIVE_API_PARAMS,
    REMOTIVE_API_URL,
    SOLIDJOBS_API_URL,
    SOLIDJOBS_HEADERS,
)
from src.http_client import get_json_with_retry

logger = logging.getLogger(__name__)


def fetch_remotive_offers(
    url: str = REMOTIVE_API_URL,
    params: dict | None = None,
) -> list[dict]:
    query_params = params if params is not None else REMOTIVE_API_PARAMS
    logger.info("Fetching Remotive offers from %s", url)
    payload = get_json_with_retry(url, params=query_params)
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError(
            "Unexpected response format from Remotive API: missing 'jobs' list."
        )
    jobs = payload["jobs"]
    logger.info("Fetched %d offers from Remotive.", len(jobs))
    return jobs


def fetch_justjoin_offers(url: str = JUSTJOIN_API_URL) -> list[dict]:
    logger.info("Fetching JustJoin.it offers from %s", url)
    payload = get_json_with_retry(url)
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        jobs = payload["data"]
    elif isinstance(payload, list):
        jobs = payload
    else:
        raise ValueError("Unexpected response format from JustJoin.it API.")
    logger.info("Fetched %d offers from JustJoin.it.", len(jobs))
    return jobs


def fetch_solidjobs_offers(url: str = SOLIDJOBS_API_URL) -> list[dict]:
    logger.info("Fetching Solid.jobs offers from %s", url)
    payload = get_json_with_retry(url, headers=SOLIDJOBS_HEADERS)
    if isinstance(payload, list):
        jobs = payload
    elif isinstance(payload, dict) and isinstance(payload.get("offers"), list):
        jobs = payload["offers"]
    else:
        raise ValueError("Unexpected response format from Solid.jobs API.")
    logger.info("Fetched %d offers from Solid.jobs.", len(jobs))
    return jobs


def fetch_jobicy_offers(
    url: str = JOBICY_API_URL,
    params: dict | None = None,
) -> list[dict]:
    query_params = params if params is not None else JOBICY_API_PARAMS
    logger.info("Fetching Jobicy offers from %s", url)
    payload = get_json_with_retry(url, params=query_params)
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise ValueError(
            "Unexpected response format from Jobicy API: missing 'jobs' list."
        )
    jobs = payload["jobs"]
    logger.info("Fetched %d offers from Jobicy.", len(jobs))
    return jobs


EXTRACTORS: dict[str, Callable[[], list[dict]]] = {
    "remotive": fetch_remotive_offers,
    "justjoinit": fetch_justjoin_offers,
    "solidjobs": fetch_solidjobs_offers,
    "jobicy": fetch_jobicy_offers,
}
SUPPORTED_SOURCES: tuple[str, ...] = tuple(EXTRACTORS.keys())


def save_raw_offers(
    jobs: list[dict],
    source: str = "remotive",
    output_dir: Path = RAW_DATA_DIR,
) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    file_path = output_dir / f"{source}_jobs_{timestamp}.json"

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(jobs, file, ensure_ascii=False, indent=2)

    logger.info("Saved raw %s data to %s", source, file_path)
    return file_path


def run_extract(
    source: str = "all",
    output_dir: Path = RAW_DATA_DIR,
) -> dict[str, Path]:
    if source == "all":
        sources = SUPPORTED_SOURCES
    elif source in EXTRACTORS:
        sources = (source,)
    else:
        raise ValueError(f"Unsupported source: {source}")

    saved_files: dict[str, Path] = {}
    for src in sources:
        jobs = EXTRACTORS[src]()
        saved_files[src] = save_raw_offers(jobs, source=src, output_dir=output_dir)

    return saved_files


if __name__ == "__main__":
    run_extract()
