import logging
import time
from typing import Any

import httpx

from src.config import (
    DEFAULT_HTTP_HEADERS,
    HTTP_BACKOFF_FACTOR,
    HTTP_MAX_RETRIES,
    HTTP_TIMEOUT,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def get_json_with_retry(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = HTTP_TIMEOUT,
    max_retries: int = HTTP_MAX_RETRIES,
    backoff_factor: float = HTTP_BACKOFF_FACTOR,
) -> Any:
    """Perform HTTP GET with exponential backoff on transient failures."""
    merged_headers = {**DEFAULT_HTTP_HEADERS, **(headers or {})}

    with httpx.Client(timeout=timeout, headers=merged_headers) as client:
        for attempt in range(1, max_retries + 1):
            try:
                response = client.get(url, params=params)
                if (
                    response.status_code in RETRYABLE_STATUS_CODES
                    and attempt < max_retries
                ):
                    delay = backoff_factor * (2 ** (attempt - 1))
                    logger.warning(
                        "HTTP %d from %s (attempt %d/%d). Retrying in %.1fs...",
                        response.status_code,
                        url,
                        attempt,
                        max_retries,
                        delay,
                    )
                    time.sleep(delay)
                    continue

                response.raise_for_status()
                return response.json()
            except httpx.TransportError as exc:
                if attempt == max_retries:
                    raise
                delay = backoff_factor * (2 ** (attempt - 1))
                logger.warning(
                    "Network error for %s (%s, attempt %d/%d). Retrying in %.1fs...",
                    url,
                    exc,
                    attempt,
                    max_retries,
                    delay,
                )
                time.sleep(delay)

    raise RuntimeError(f"Exhausted retries for {url}")
