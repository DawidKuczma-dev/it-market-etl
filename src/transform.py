import json
import logging
import re
from pathlib import Path

import httpx
import pandas as pd

from src.config import RAW_DATA_DIR
from src.nbp import convert_to_pln, fetch_nbp_rates

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

REQUIRED_COLUMNS: set[str] = {"id", "title", "company_name"}

OUTPUT_COLUMNS: list[str] = [
    "external_id",
    "title",
    "company_name",
    "experience_level",
    "location",
    "job_type",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_min_pln",
    "salary_max_pln",
    "technologies",
    "published_at",
    "url",
]

TECH_ALIASES: dict[str, str] = {
    "js": "javascript",
    "ts": "typescript",
    "reactjs": "react",
    "react.js": "react",
    "react js": "react",
    "nodejs": "node.js",
    "postgres": "postgresql",
    "py": "python",
    "aws": "amazon web services",
    "k8s": "kubernetes",
    "ror": "ruby/rails",
}


def _get_series(df: pd.DataFrame, column: str, default: object = None) -> pd.Series:
    """Return a DataFrame column as a Series aligned to df.index, or a default Series."""
    if column in df.columns:
        return df[column]
    return pd.Series([default] * len(df), index=df.index)


def get_latest_raw_file(raw_dir: Path = RAW_DATA_DIR) -> Path:
    """Return the path to the most recent raw JSON file in data/raw."""
    files = sorted(raw_dir.glob("remotive_jobs_*.json"))
    if not files:
        raise FileNotFoundError(
            f"No JSON files found in {raw_dir}. Run: python -m src.extract"
        )
    return files[-1]


def infer_experience_level(title: str) -> str:
    """Infer seniority level from the job title."""
    title_lower = title.lower()
    if any(word in title_lower for word in ("intern", "internship", "trainee", "staż")):
        return "intern"
    if any(word in title_lower for word in ("junior", "jr.", "jr ", "entry")):
        return "junior"
    if any(
        word in title_lower
        for word in ("senior", "sr.", "sr ", "lead", "principal", "staff")
    ):
        return "senior"
    return "mid"


CURRENCY_CODES: tuple[str, ...] = (
    "CAD",
    "AUD",
    "NZD",
    "SGD",
    "USD",
    "EUR",
    "GBP",
    "PLN",
    "CHF",
)


def _detect_currency(text: str) -> str | None:
    """Detect currency ISO code, prioritizing explicit ISO codes over symbols."""
    upper = text.upper()
    for code in CURRENCY_CODES:
        if re.search(rf"\b{code}\b", upper):
            return code
    if "$" in text:
        return "USD"
    if "€" in text:
        return "EUR"
    if "£" in text:
        return "GBP"
    if "ZŁ" in upper:
        return "PLN"
    return None


RANGE_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*([kK]?)\s*(?:-|–|—|\bto\b|\bdo\b)\s*"
    r"(?:[$€£]|[A-Z]{3}\s*)?(\d+(?:\.\d+)?)\s*([kK]?)",
    re.IGNORECASE,
)
SINGLE_AMOUNT_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*([kK]?)")


def parse_salary(
    raw_salary: str | None,
) -> tuple[float | None, float | None, str | None]:
    """Parse salary text (e.g. '$120,000 - $150,000', '$80k - $100k') into numbers."""
    if not raw_salary or not isinstance(raw_salary, str):
        return None, None, None

    currency = _detect_currency(raw_salary)
    if currency is None:
        return None, None, None

    # Skip hourly/daily rates so they do not distort annual/monthly salary averages
    if re.search(r"(/|\bper\b)\s*(h|hr|hour|day)\b", raw_salary, re.IGNORECASE):
        return None, None, None

    # Strip '401k' benefit mentions so they are not parsed as a 401,000 salary
    cleaned_text = re.sub(r"\b401\s*\(?k\)?\b", "", raw_salary, flags=re.IGNORECASE)
    # Isolate base compensation before '+' or bonus clauses
    base_part = re.split(
        r"\+|\b(?:signing|annual|performance)?\s*bonus\b",
        cleaned_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    # Normalize thousand separators ('120,000' -> '120000', '15 000' -> '15000')
    base_part = re.sub(r"(?<=\d)[,\s](?=\d{3}\b)", "", base_part)

    range_match = RANGE_PATTERN.search(base_part)
    if range_match:
        low_str, low_k, high_str, high_k = range_match.groups()
        low, high = float(low_str), float(high_str)
        has_k = low_k.lower() == "k" or high_k.lower() == "k"
        if low_k.lower() == "k" or (has_k and low < 1000):
            low *= 1000
        if high_k.lower() == "k" or (has_k and high < 1000):
            high *= 1000
        if low >= 300 and high >= 300:
            return (min(low, high), max(low, high), currency)

    for num_str, suffix in SINGLE_AMOUNT_PATTERN.findall(base_part):
        value = float(num_str)
        if suffix.lower() == "k":
            value *= 1000
        if value >= 300:
            return value, value, currency

    return None, None, None


def normalize_technologies(tags: list[object] | None) -> list[str]:
    """Normalize technology names and remove duplicates within a single offer."""
    if not isinstance(tags, list):
        return []

    normalized: list[str] = []
    for tag in tags:
        if not isinstance(tag, str):
            continue
        clean_tag = tag.strip().lower()
        if not clean_tag:
            continue
        mapped_tag = TECH_ALIASES.get(clean_tag, clean_tag)
        if mapped_tag not in normalized:
            normalized.append(mapped_tag)

    return normalized


def transform_offers(
    raw_jobs: list[dict], fx_rates: dict[str, float] | None = None
) -> pd.DataFrame:
    """Clean and standardize raw job offers into a normalized DataFrame."""
    if not raw_jobs:
        logger.warning("Received an empty list of offers for transformation.")
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df = pd.DataFrame(raw_jobs)
    missing_cols = REQUIRED_COLUMNS - set(df.columns)
    if missing_cols:
        raise ValueError(
            f"Missing required columns in input data: {sorted(missing_cols)}"
        )

    initial_count = len(df)

    # Drop incomplete or blank records BEFORE deduplicating so a malformed first row
    # does not shadow a valid duplicate with the same ID
    df = df.dropna(subset=["id", "title", "company_name"]).copy()
    df["title"] = df["title"].astype(str).str.strip()
    df["company_name"] = df["company_name"].astype(str).str.strip()
    df = df[
        (df["id"].astype(str).str.strip() != "")
        & (df["title"] != "")
        & (df["company_name"] != "")
    ]
    df = df.drop_duplicates(subset=["id"])

    if df.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df["location"] = (
        _get_series(df, "candidate_required_location", "Remote")
        .fillna("Remote")
        .astype(str)
        .str.strip()
    )
    df["job_type"] = (
        _get_series(df, "job_type", "unknown").fillna("unknown").astype(str).str.strip()
    )

    df["experience_level"] = df["title"].apply(infer_experience_level)
    salary_parsed = _get_series(df, "salary", None).apply(parse_salary)
    df["salary_min"] = salary_parsed.apply(lambda item: item[0])
    df["salary_max"] = salary_parsed.apply(lambda item: item[1])
    df["salary_currency"] = salary_parsed.apply(lambda item: item[2])

    rates = fx_rates if fx_rates is not None else {"PLN": 1.0}
    df["salary_min_pln"] = df.apply(
        lambda r: convert_to_pln(r["salary_min"], r["salary_currency"], rates),
        axis=1,
    )
    df["salary_max_pln"] = df.apply(
        lambda r: convert_to_pln(r["salary_max"], r["salary_currency"], rates),
        axis=1,
    )

    df["technologies"] = _get_series(df, "tags", None).apply(normalize_technologies)
    df["published_at"] = pd.to_datetime(
        _get_series(df, "publication_date", None), errors="coerce", utc=True
    )
    df["url"] = _get_series(df, "url", "").fillna("").astype(str).str.strip()

    cleaned_df = df.rename(columns={"id": "external_id"})[OUTPUT_COLUMNS]

    logger.info(
        "Transformation completed: %d -> %d unique offers.",
        initial_count,
        len(cleaned_df),
    )
    return cleaned_df


def run_transform(
    file_path: Path | None = None,
    fx_rates: dict[str, float] | None = None,
) -> pd.DataFrame:
    target_file = file_path or get_latest_raw_file()
    logger.info("Loading raw file: %s", target_file)

    with target_file.open("r", encoding="utf-8") as file:
        raw_jobs = json.load(file)

    rates = fx_rates
    if rates is None:
        try:
            rates = fetch_nbp_rates()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "Could not fetch NBP rates (%s); skipping PLN conversion.", exc
            )
            rates = {"PLN": 1.0}

    return transform_offers(raw_jobs, fx_rates=rates)


if __name__ == "__main__":
    result_df = run_transform()
    if result_df.empty:
        print("No offers left after transformation.")
    else:
        print("\n--- TRANSFORMED DATA PREVIEW ---")
        print(
            result_df[
                [
                    "external_id",
                    "title",
                    "experience_level",
                    "salary_min",
                    "salary_max",
                    "salary_currency",
                ]
            ].head(10)
        )
        print("\n--- EXPERIENCE LEVEL DISTRIBUTION ---")
        print(result_df["experience_level"].value_counts())
