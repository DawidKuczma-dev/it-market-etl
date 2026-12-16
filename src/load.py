import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from src.config import DATABASE_URL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
MIGRATIONS_DIR = SQL_DIR / "migrations"


def get_engine(db_url: str = DATABASE_URL) -> Engine:
    """Create a SQLAlchemy engine configured for the psycopg v3 driver."""
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(db_url)


def _to_sql_scalar(value: object) -> object:
    """Convert Pandas NaN/NaT values to None so PostgreSQL accepts them as NULL."""
    if value is None or isinstance(value, list):
        return value
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    return value


def _upsert_company(conn: Connection, company_name: str) -> int:
    """Insert a company or fetch its existing ID."""
    query = text(
        """
        INSERT INTO companies (name)
        VALUES (:name)
        ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
        RETURNING id;
        """
    )
    return conn.execute(query, {"name": company_name}).scalar_one()


def _upsert_job_offer(conn: Connection, company_id: int, row: dict) -> int:
    query = text(
        """
        INSERT INTO job_offers (
            source,
            external_id,
            company_id,
            title,
            experience_level,
            location,
            job_type,
            salary_min,
            salary_max,
            salary_currency,
            salary_min_pln,
            salary_max_pln,
            published_at,
            url
        )
        VALUES (
            :source,
            :external_id,
            :company_id,
            :title,
            :experience_level,
            :location,
            :job_type,
            :salary_min,
            :salary_max,
            :salary_currency,
            :salary_min_pln,
            :salary_max_pln,
            :published_at,
            :url
        )
        ON CONFLICT (source, external_id) DO UPDATE SET
            company_id = EXCLUDED.company_id,
            title = EXCLUDED.title,
            experience_level = EXCLUDED.experience_level,
            location = EXCLUDED.location,
            job_type = EXCLUDED.job_type,
            salary_min = EXCLUDED.salary_min,
            salary_max = EXCLUDED.salary_max,
            salary_currency = EXCLUDED.salary_currency,
            salary_min_pln = EXCLUDED.salary_min_pln,
            salary_max_pln = EXCLUDED.salary_max_pln,
            published_at = EXCLUDED.published_at,
            url = EXCLUDED.url,
            updated_at = CURRENT_TIMESTAMP
        RETURNING id;
        """
    )
    params = {
        "source": str(row.get("source") or "remotive"),
        "external_id": str(row["external_id"]),
        "company_id": company_id,
        "title": row["title"],
        "experience_level": _to_sql_scalar(row.get("experience_level")),
        "location": _to_sql_scalar(row.get("location")),
        "job_type": _to_sql_scalar(row.get("job_type")),
        "salary_min": _to_sql_scalar(row.get("salary_min")),
        "salary_max": _to_sql_scalar(row.get("salary_max")),
        "salary_currency": _to_sql_scalar(row.get("salary_currency")),
        "salary_min_pln": _to_sql_scalar(row.get("salary_min_pln")),
        "salary_max_pln": _to_sql_scalar(row.get("salary_max_pln")),
        "published_at": _to_sql_scalar(row.get("published_at")),
        "url": _to_sql_scalar(row.get("url")),
    }
    return conn.execute(query, params).scalar_one()


def _sync_offer_technologies(
    conn: Connection, offer_id: int, technologies: list[str]
) -> None:
    """Upsert technologies and link them to the given job offer."""
    conn.execute(
        text("DELETE FROM offer_technologies WHERE offer_id = :offer_id;"),
        {"offer_id": offer_id},
    )

    upsert_tech = text(
        """
        INSERT INTO technologies (name)
        VALUES (:name)
        ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
        RETURNING id;
        """
    )
    link_tech = text(
        """
        INSERT INTO offer_technologies (offer_id, technology_id)
        VALUES (:offer_id, :technology_id)
        ON CONFLICT DO NOTHING;
        """
    )

    for tech_name in technologies:
        tech_id = conn.execute(upsert_tech, {"name": tech_name}).scalar_one()
        conn.execute(link_tech, {"offer_id": offer_id, "technology_id": tech_id})


def apply_migrations(conn: Connection, migrations_dir: Path = MIGRATIONS_DIR) -> None:
    """Apply idempotent schema and migration SQL scripts on PostgreSQL."""
    if conn.dialect.name != "postgresql":
        return

    init_file = SQL_DIR / "init.sql"
    if init_file.exists():
        conn.execute(text(init_file.read_text(encoding="utf-8")))

    if migrations_dir.exists():
        for migration_file in sorted(migrations_dir.glob("*.sql")):
            logger.info("Applying database migration: %s", migration_file.name)
            conn.execute(text(migration_file.read_text(encoding="utf-8")))


def load_offers(df: pd.DataFrame, engine: Engine | None = None) -> int:
    """Load transformed job offers, companies, and technologies into PostgreSQL."""
    db_engine = engine or get_engine()

    with db_engine.begin() as conn:
        apply_migrations(conn)

        if df.empty:
            logger.warning("Received an empty DataFrame. Nothing to load.")
            return 0

        loaded_count = 0
        for row in df.to_dict(orient="records"):
            company_id = _upsert_company(conn, row["company_name"])
            offer_id = _upsert_job_offer(conn, company_id, row)
            technologies = row.get("technologies") or []
            _sync_offer_technologies(conn, offer_id, technologies)
            loaded_count += 1

    logger.info("Successfully upserted %d job offers into PostgreSQL.", loaded_count)
    return loaded_count
