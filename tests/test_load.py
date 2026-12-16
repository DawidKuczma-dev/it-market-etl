import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from src.load import load_offers


@pytest.fixture
def sqlite_engine() -> Engine:
    """Create an in-memory SQLite database matching the PostgreSQL schema."""
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE companies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE job_offers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    external_id TEXT UNIQUE NOT NULL,
                    company_id INTEGER NOT NULL REFERENCES companies(id),
                    title TEXT NOT NULL,
                    experience_level TEXT,
                    location TEXT,
                    job_type TEXT,
                    salary_min REAL,
                    salary_max REAL,
                    salary_currency TEXT,
                    salary_min_pln REAL,
                    salary_max_pln REAL,
                    published_at TEXT,
                    url TEXT,
                    updated_at TEXT
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE technologies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE offer_technologies (
                    offer_id INTEGER NOT NULL REFERENCES job_offers(id),
                    technology_id INTEGER NOT NULL REFERENCES technologies(id),
                    PRIMARY KEY (offer_id, technology_id)
                );
                """
            )
        )
    return engine


def test_load_offers_inserts_and_is_idempotent(sqlite_engine: Engine) -> None:
    df = pd.DataFrame(
        [
            {
                "external_id": "101",
                "title": "Junior Python Developer",
                "company_name": "Acme Corp",
                "experience_level": "junior",
                "location": "Remote",
                "job_type": "full_time",
                "salary_min": 80000.0,
                "salary_max": 100000.0,
                "salary_currency": "USD",
                "salary_min_pln": 320000.0,
                "salary_max_pln": 400000.0,
                "technologies": ["python", "postgresql"],
                "published_at": pd.Timestamp("2026-12-01T10:00:00Z"),
                "url": "https://example.com/101",
            }
        ]
    )

    first_count = load_offers(df, engine=sqlite_engine)
    assert first_count == 1

    # Second run with updated title and changed technologies should update, not duplicate
    df_updated = df.copy()
    df_updated.loc[0, "title"] = "Mid Python Developer"
    df_updated.at[0, "technologies"] = ["python", "docker"]
    df_updated.loc[0, "salary_min_pln"] = 324000.0

    second_count = load_offers(df_updated, engine=sqlite_engine)
    assert second_count == 1

    with sqlite_engine.connect() as conn:
        offers = conn.execute(
            text(
                "SELECT title, updated_at, salary_min_pln, salary_max_pln FROM job_offers"
            )
        ).fetchall()
        companies = conn.execute(text("SELECT name FROM companies")).fetchall()
        linked_techs = conn.execute(
            text(
                """
                SELECT t.name
                FROM technologies t
                JOIN offer_technologies ot ON t.id = ot.technology_id
                ORDER BY t.name
                """
            )
        ).fetchall()

    assert len(offers) == 1
    assert offers[0][0] == "Mid Python Developer"
    assert offers[0][1] is not None
    assert offers[0][2] == 324000.0
    assert offers[0][3] == 400000.0
    assert companies == [("Acme Corp",)]
    assert linked_techs == [("docker",), ("python",)]


def test_load_offers_converts_nan_and_nat_to_null(sqlite_engine: Engine) -> None:
    df = pd.DataFrame(
        [
            {
                "external_id": "202",
                "title": "Backend Engineer",
                "company_name": "Beta Ltd",
                "experience_level": "mid",
                "location": "Europe",
                "job_type": "contract",
                "salary_min": float("nan"),
                "salary_max": float("nan"),
                "salary_currency": None,
                "salary_min_pln": float("nan"),
                "salary_max_pln": float("nan"),
                "technologies": [],
                "published_at": pd.NaT,
                "url": "https://example.com/202",
            }
        ]
    )

    assert load_offers(df, engine=sqlite_engine) == 1

    with sqlite_engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT salary_min, salary_max, salary_currency,
                       salary_min_pln, salary_max_pln, published_at
                FROM job_offers
                """
            )
        ).fetchone()

    assert row == (None, None, None, None, None, None)


def test_load_offers_empty_dataframe(sqlite_engine: Engine) -> None:
    assert load_offers(pd.DataFrame(), engine=sqlite_engine) == 0
