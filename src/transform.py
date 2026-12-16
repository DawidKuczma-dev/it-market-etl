import json
import logging
import re
from pathlib import Path

import httpx
import pandas as pd

from src.config import RAW_DATA_DIR
from src.nbp import convert_to_pln, fetch_nbp_rates

logger = logging.getLogger(__name__)

OUTPUT_COLUMNS: list[str] = [
    "source",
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
    if column in df.columns:
        return df[column]
    return pd.Series([default] * len(df), index=df.index)


def get_latest_raw_file(
    source: str = "remotive",
    raw_dir: Path = RAW_DATA_DIR,
) -> Path:
    files = sorted(raw_dir.glob(f"{source}_jobs_*.json"))
    if not files:
        raise FileNotFoundError(
            f"No {source} JSON files found in {raw_dir}. Run: python -m src.extract"
        )
    return files[-1]


def infer_experience_level(title: str) -> str:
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


def normalize_experience_level(raw_level: object, title: str) -> str:
    if isinstance(raw_level, str):
        cleaned = raw_level.strip().lower()
        mapping = {
            "intern": "intern",
            "junior": "junior",
            "mid": "mid",
            "regular": "mid",
            "senior": "senior",
            "c_level": "senior",
        }
        if cleaned in mapping:
            return mapping[cleaned]
    return infer_experience_level(title)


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
    if not raw_salary or not isinstance(raw_salary, str):
        return None, None, None

    currency = _detect_currency(raw_salary)
    if currency is None:
        return None, None, None

    if re.search(r"(/|\bper\b)\s*(h|hr|hour|day)\b", raw_salary, re.IGNORECASE):
        return None, None, None

    cleaned_text = re.sub(r"\b401\s*\(?k\)?\b", "", raw_salary, flags=re.IGNORECASE)
    base_part = re.split(
        r"\+|\b(?:signing|annual|performance)?\s*bonus\b",
        cleaned_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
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


def _parse_justjoin_employment(
    employment_types: object,
    fallback_working_time: object,
) -> tuple[float | None, float | None, str | None, str]:
    fallback_type = (
        str(fallback_working_time).strip().lower()
        if isinstance(fallback_working_time, str) and fallback_working_time.strip()
        else "unknown"
    )
    if not isinstance(employment_types, list) or not employment_types:
        return None, None, None, fallback_type

    valid_entries = [
        item
        for item in employment_types
        if isinstance(item, dict) and item.get("currencySource") != "conversion"
    ]
    if not valid_entries:
        valid_entries = [item for item in employment_types if isinstance(item, dict)]

    # Prefer entries with disclosed salary, prioritizing B2B or permanent contracts
    priority = {"b2b": 0, "permanent": 1}
    paid_entries = [
        item
        for item in valid_entries
        if item.get("from") is not None or item.get("to") is not None
    ]
    candidates = paid_entries or valid_entries
    chosen = min(
        candidates,
        key=lambda item: priority.get(str(item.get("type", "")).lower(), 9),
    )

    raw_type = chosen.get("type")
    job_type = (
        str(raw_type).strip().lower()
        if isinstance(raw_type, str) and raw_type.strip()
        else fallback_type
    )

    raw_from = chosen.get("from")
    raw_to = chosen.get("to")
    raw_currency = chosen.get("currency")
    if (raw_from is None and raw_to is None) or not isinstance(raw_currency, str):
        return None, None, None, job_type

    low = float(raw_from if raw_from is not None else raw_to)
    high = float(raw_to if raw_to is not None else raw_from)
    currency = raw_currency.strip().upper()
    if not currency:
        return None, None, None, job_type

    return min(low, high), max(low, high), currency, job_type


def normalize_technologies(tags: list[object] | None) -> list[str]:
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


def _extract_justjoin_skills(row: pd.Series) -> list[str]:
    raw_names: list[object] = []
    for field in ("requiredSkills", "niceToHaveSkills"):
        items = row.get(field)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    raw_names.append(item.get("name"))
                elif isinstance(item, str):
                    raw_names.append(item)
    return normalize_technologies(raw_names)


def _attach_pln_salaries(
    df: pd.DataFrame,
    fx_rates: dict[str, float] | None,
) -> pd.DataFrame:
    rates = fx_rates if fx_rates is not None else {"PLN": 1.0}
    df["salary_min_pln"] = df.apply(
        lambda r: convert_to_pln(r["salary_min"], r["salary_currency"], rates),
        axis=1,
    )
    df["salary_max_pln"] = df.apply(
        lambda r: convert_to_pln(r["salary_max"], r["salary_currency"], rates),
        axis=1,
    )
    return df


def _transform_remotive(
    raw_jobs: list[dict],
    fx_rates: dict[str, float] | None = None,
) -> pd.DataFrame:
    df = pd.DataFrame(raw_jobs)
    required = {"id", "title", "company_name"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in input data: {sorted(missing)}")

    initial_count = len(df)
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

    df["source"] = "remotive"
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
    df = _attach_pln_salaries(df, fx_rates)

    df["technologies"] = _get_series(df, "tags", None).apply(normalize_technologies)
    df["published_at"] = pd.to_datetime(
        _get_series(df, "publication_date", None), errors="coerce", utc=True
    )
    df["url"] = _get_series(df, "url", "").fillna("").astype(str).str.strip()

    cleaned_df = df.rename(columns={"id": "external_id"})[OUTPUT_COLUMNS]
    logger.info(
        "Transformed Remotive offers: %d -> %d unique records.",
        initial_count,
        len(cleaned_df),
    )
    return cleaned_df


def _format_justjoin_location(row: pd.Series) -> str:
    city = str(row.get("city") or "").strip()
    workplace = str(row.get("workplaceType") or "").strip().lower()
    if city and workplace:
        return f"{city} ({workplace})"
    if city:
        return city
    if workplace == "remote":
        return "Remote"
    return "Poland"


def _transform_justjoin(
    raw_jobs: list[dict],
    fx_rates: dict[str, float] | None = None,
) -> pd.DataFrame:
    df = pd.DataFrame(raw_jobs)
    required = {"guid", "title", "companyName"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in input data: {sorted(missing)}")

    initial_count = len(df)
    df = df.dropna(subset=["guid", "title", "companyName"]).copy()
    df["external_id"] = df["guid"].astype(str).str.strip()
    df["title"] = df["title"].astype(str).str.strip()
    df["company_name"] = df["companyName"].astype(str).str.strip()
    df = df[
        (df["external_id"] != "") & (df["title"] != "") & (df["company_name"] != "")
    ]
    df = df.drop_duplicates(subset=["external_id"])

    if df.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    df["source"] = "justjoinit"
    df["location"] = df.apply(_format_justjoin_location, axis=1)
    df["experience_level"] = df.apply(
        lambda r: normalize_experience_level(r.get("experienceLevel"), r["title"]),
        axis=1,
    )

    parsed_emp = df.apply(
        lambda r: _parse_justjoin_employment(
            r.get("employmentTypes"), r.get("workingTime")
        ),
        axis=1,
    )
    df["salary_min"] = parsed_emp.apply(lambda item: item[0])
    df["salary_max"] = parsed_emp.apply(lambda item: item[1])
    df["salary_currency"] = parsed_emp.apply(lambda item: item[2])
    df["job_type"] = parsed_emp.apply(lambda item: item[3])
    df = _attach_pln_salaries(df, fx_rates)

    df["technologies"] = df.apply(_extract_justjoin_skills, axis=1)
    df["published_at"] = pd.to_datetime(
        _get_series(df, "publishedAt", None), errors="coerce", utc=True
    )
    slugs = _get_series(df, "slug", "").fillna("").astype(str).str.strip()
    df["url"] = slugs.apply(lambda s: f"https://justjoin.it/job-offer/{s}" if s else "")

    cleaned_df = df[OUTPUT_COLUMNS]
    logger.info(
        "Transformed JustJoin.it offers: %d -> %d unique records.",
        initial_count,
        len(cleaned_df),
    )
    return cleaned_df


def transform_offers(
    raw_jobs: list[dict],
    source: str = "remotive",
    fx_rates: dict[str, float] | None = None,
) -> pd.DataFrame:
    if not raw_jobs:
        logger.warning("Received empty offer list for source=%s.", source)
        return pd.DataFrame(columns=OUTPUT_COLUMNS)

    if source == "remotive":
        return _transform_remotive(raw_jobs, fx_rates=fx_rates)
    if source == "justjoinit":
        return _transform_justjoin(raw_jobs, fx_rates=fx_rates)
    raise ValueError(f"Unsupported source: {source}")


def _detect_source_from_filename(file_path: Path) -> str:
    if file_path.name.startswith("justjoinit_jobs_"):
        return "justjoinit"
    return "remotive"


def run_transform(
    file_path: Path | None = None,
    source: str = "remotive",
    fx_rates: dict[str, float] | None = None,
) -> pd.DataFrame:
    target_file = file_path or get_latest_raw_file(source=source)
    resolved_source = _detect_source_from_filename(target_file) if file_path else source
    logger.info("Loading raw file: %s (source=%s)", target_file, resolved_source)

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

    return transform_offers(raw_jobs, source=resolved_source, fx_rates=rates)
