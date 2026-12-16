import logging
import math

import httpx

logger = logging.getLogger(__name__)

NBP_TABLE_A_URL = "https://api.nbp.pl/api/exchangerates/tables/A/"


def fetch_nbp_rates(
    url: str = NBP_TABLE_A_URL,
    timeout: float = 10.0,
) -> dict[str, float]:
    """Fetch mid exchange rates against PLN from NBP Table A."""
    logger.info("Fetching NBP exchange rates from %s", url)
    with httpx.Client(timeout=timeout) as client:
        response = client.get(url, params={"format": "json"})
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        raise ValueError("Unexpected response format from NBP API.")

    table = payload[0]
    rates: dict[str, float] = {"PLN": 1.0}
    for item in table.get("rates", []):
        code = item.get("code")
        mid = item.get("mid")
        if isinstance(code, str) and code.strip() and isinstance(mid, (int, float)):
            rates[code.strip().upper()] = float(mid)

    logger.info(
        "Loaded %d rates from NBP (effectiveDate=%s).",
        len(rates) - 1,
        table.get("effectiveDate"),
    )
    return rates


def convert_to_pln(
    amount: float | None,
    currency: str | None,
    rates: dict[str, float],
) -> float | None:
    if amount is None or not math.isfinite(amount) or not currency:
        return None
    normalized_currency = currency.strip().upper()
    if not normalized_currency:
        return None
    rate = rates.get(normalized_currency)
    if rate is None:
        return None
    return round(amount * rate, 2)
