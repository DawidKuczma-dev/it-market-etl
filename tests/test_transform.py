import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from src.transform import (
    OUTPUT_COLUMNS,
    infer_experience_level,
    normalize_technologies,
    parse_salary,
    run_transform,
    transform_offers,
)


@pytest.mark.parametrize(
    ("raw_salary", "expected"),
    [
        ("$120,000 - $150,000", (120000.0, 150000.0, "USD")),
        ("$80k - $100k", (80000.0, 100000.0, "USD")),
        ("USD 50 - 60k", (50000.0, 60000.0, "USD")),
        ("CAD $100,000 - $120,000", (100000.0, 120000.0, "CAD")),
        ("AUD $90k - $110k", (90000.0, 110000.0, "AUD")),
        ("$800 - $900 per month", (800.0, 900.0, "USD")),
        ("€70,000", (70000.0, 70000.0, "EUR")),
        ("$120,000 + 401k", (120000.0, 120000.0, "USD")),
        ("USD 120,000 base + USD 5,000 signing bonus", (120000.0, 120000.0, "USD")),
        ("$100,000 - $120,000 + $10,000 bonus", (100000.0, 120000.0, "USD")),
        ("$50 - $60 / hour", (None, None, None)),
        ("Competitive salary", (None, None, None)),
        (None, (None, None, None)),
    ],
)
def test_parse_salary(raw_salary: str | None, expected: tuple) -> None:
    assert parse_salary(raw_salary) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Python Intern", "intern"),
        ("Junior Backend Engineer", "junior"),
        ("Senior Data Engineer", "senior"),
        ("Python Developer", "mid"),
    ],
)
def test_infer_experience_level(title: str, expected: str) -> None:
    assert infer_experience_level(title) == expected


def test_normalize_technologies_handles_aliases_and_invalid_items() -> None:
    raw_tags = ["JS", "JavaScript", " postgres ", None, 123, "", "K8s"]
    assert normalize_technologies(raw_tags) == [
        "javascript",
        "postgresql",
        "kubernetes",
    ]


def test_transform_offers_empty_input() -> None:
    df = transform_offers([])
    assert df.empty
    assert list(df.columns) == OUTPUT_COLUMNS


def test_transform_offers_missing_optional_columns_and_duplicates() -> None:
    raw_jobs = [
        {"id": 101, "title": "Junior Python Dev", "company_name": "Acme"},
        {"id": 101, "title": "Junior Python Dev", "company_name": "Acme"},
    ]
    df = transform_offers(raw_jobs)
    assert len(df) == 1
    assert df.iloc[0]["location"] == "Remote"
    assert df.iloc[0]["job_type"] == "unknown"
    assert df.iloc[0]["technologies"] == []


def test_transform_offers_keeps_valid_duplicate_when_first_is_incomplete() -> None:
    raw_jobs = [
        {"id": 202, "title": None, "company_name": "Acme"},
        {"id": 202, "title": "   ", "company_name": "Acme"},
        {"id": 202, "title": "Backend Engineer", "company_name": "Acme"},
    ]
    df = transform_offers(raw_jobs)
    assert len(df) == 1
    assert df.iloc[0]["external_id"] == 202
    assert df.iloc[0]["title"] == "Backend Engineer"


def test_transform_offers_drops_whitespace_only_required_fields() -> None:
    raw_jobs = [
        {"id": 301, "title": "   ", "company_name": "Acme"},
        {"id": 302, "title": "Data Engineer", "company_name": "   "},
    ]
    df = transform_offers(raw_jobs)
    assert df.empty
    assert list(df.columns) == OUTPUT_COLUMNS


def test_transform_offers_raises_on_missing_required_columns() -> None:
    with pytest.raises(ValueError, match="Missing required columns"):
        transform_offers([{"id": 1, "title": "Developer"}])


def test_transform_offers_converts_salary_to_pln() -> None:
    raw_jobs = [
        {
            "id": "501",
            "title": "Senior Python Developer",
            "company_name": "Acme",
            "salary": "$100,000 - $120,000",
        }
    ]
    df = transform_offers(raw_jobs, fx_rates={"PLN": 1.0, "USD": 4.0})

    assert df.iloc[0]["salary_min"] == 100000.0
    assert df.iloc[0]["salary_max"] == 120000.0
    assert df.iloc[0]["salary_min_pln"] == 33333.33
    assert df.iloc[0]["salary_max_pln"] == 40000.0


@pytest.mark.parametrize(
    "error",
    [httpx.HTTPError("NBP down"), ValueError("Invalid NBP payload")],
)
def test_run_transform_falls_back_when_nbp_fails(
    error: Exception,
    tmp_path: Path,
) -> None:
    raw_file = tmp_path / "remotive_jobs_20261215_120000.json"
    raw_file.write_text(
        json.dumps(
            [
                {
                    "id": "502",
                    "title": "Backend Engineer",
                    "company_name": "Beta",
                    "salary": "$80,000",
                }
            ]
        ),
        encoding="utf-8",
    )

    with patch("src.transform.fetch_nbp_rates", side_effect=error):
        df = run_transform(file_path=raw_file)

    assert df.iloc[0]["salary_min"] == 80000.0
    assert df.iloc[0]["salary_min_pln"] is None
    assert df.iloc[0]["salary_max_pln"] is None


def test_transform_justjoin_offers_filters_converted_currencies() -> None:
    raw_jobs = [
        {
            "guid": "abc-123",
            "slug": "acme-python-dev-krakow",
            "title": "Python Developer",
            "companyName": "Acme Poland",
            "experienceLevel": "junior",
            "city": "Kraków",
            "workplaceType": "hybrid",
            "workingTime": "b2b_contract",
            "publishedAt": "2026-12-16T12:00:00Z",
            "employmentTypes": [
                {
                    "from": 15000.0,
                    "to": 18000.0,
                    "currency": "PLN",
                    "currencySource": "original",
                    "type": "b2b",
                },
                {
                    "from": 3600.0,
                    "to": 4300.0,
                    "currency": "EUR",
                    "currencySource": "conversion",
                    "type": "b2b",
                },
            ],
            "requiredSkills": [{"name": "Python"}, {"name": "Postgres"}],
            "niceToHaveSkills": [{"name": "Docker"}],
        }
    ]

    df = transform_offers(raw_jobs, source="justjoinit", fx_rates={"PLN": 1.0})

    assert len(df) == 1
    row = df.iloc[0]
    assert row["source"] == "justjoinit"
    assert row["external_id"] == "abc-123"
    assert row["experience_level"] == "junior"
    assert row["location"] == "Kraków (hybrid)"
    assert row["job_type"] == "b2b"
    assert row["salary_min"] == 15000.0
    assert row["salary_max"] == 18000.0
    assert row["salary_currency"] == "PLN"
    assert row["salary_min_pln"] == 15000.0
    assert row["technologies"] == ["python", "postgresql", "docker"]
    assert row["url"] == "https://justjoin.it/job-offer/acme-python-dev-krakow"


@pytest.mark.parametrize(
    ("city", "remote_possible", "expected_location"),
    [
        ("Warszawa", "W całości", "Warszawa (remote)"),
        ("Warszawa", "Możliwa w całości", "Warszawa (remote)"),
        ("Warszawa", "Dowolnie", "Warszawa (remote)"),
        (None, "W całości", "Remote"),
        ("Kraków", "Możliwa częściowo", "Kraków (hybrid)"),
        ("Kraków", "Stacjonarnie lub zdalnie", "Kraków (hybrid)"),
        ("Gdańsk", "Brak", "Gdańsk (office)"),
        (None, "Brak", "Poland (office)"),
        ("Wrocław", "Inny tryb", "Wrocław"),
    ],
)
def test_transform_solidjobs_remote_possible_variants(
    city: str | None,
    remote_possible: str,
    expected_location: str,
) -> None:
    raw_jobs = [
        {
            "id": 101,
            "jobTitle": "Backend Developer",
            "companyName": "Acme",
            "companyCity": city,
            "remotePossible": remote_possible,
        }
    ]
    df = transform_offers(raw_jobs, source="solidjobs", fx_rates={"PLN": 1.0})
    assert df.iloc[0]["location"] == expected_location


@pytest.mark.parametrize(
    ("salary_range", "expected_min", "expected_max"),
    [
        (
            {
                "lowerBound": 16000.0,
                "upperBound": None,
                "currency": "PLN",
                "employmentType": "B2B",
                "salaryPeriod": "Month",
            },
            16000.0,
            16000.0,
        ),
        (
            {
                "lowerBound": None,
                "upperBound": 24000.0,
                "currency": "PLN",
                "employmentType": "B2B",
                "salaryPeriod": "Month",
            },
            24000.0,
            24000.0,
        ),
    ],
)
def test_transform_solidjobs_single_bound_salary(
    salary_range: dict[str, object],
    expected_min: float,
    expected_max: float,
) -> None:
    raw_jobs = [
        {
            "id": 202,
            "jobTitle": "Data Engineer",
            "companyName": "Acme",
            "salaryRange": salary_range,
        }
    ]
    df = transform_offers(raw_jobs, source="solidjobs", fx_rates={"PLN": 1.0})
    assert df.iloc[0]["salary_min"] == expected_min
    assert df.iloc[0]["salary_max"] == expected_max
    assert df.iloc[0]["salary_min_pln"] == expected_min
    assert df.iloc[0]["salary_max_pln"] == expected_max
