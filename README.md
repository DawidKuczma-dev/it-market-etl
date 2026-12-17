# it-market-etl

![CI](https://github.com/DawidKuczma-dev/it-market-etl/actions/workflows/ci.yml/badge.svg)

ETL pipeline that pulls IT job offers from four public APIs, cleans up the fields, converts salaries to monthly PLN using NBP exchange rates, and loads everything into PostgreSQL 17.

I built this so I wouldn't have to check four separate boards just to compare roles and salaries. The database will also be used as the data source for a separate job tracker app later on.

## Requirements

- Python 3.13 (matches CI)
- Docker with Docker Compose
- Internet access for fetching job board APIs and NBP exchange rates (requests use a 20s timeout)

## Sources

| Source      | Market        | Notes                                                                                                                 |
| ----------- | ------------- | --------------------------------------------------------------------------------------------------------------------- |
| Remotive    | Global remote | `software-dev` category, limit 100                                                                                    |
| JustJoin.it | Poland        | Filters out portal-converted salaries and keeps original currency only                                                |
| Solid.jobs  | Poland        | Uses a custom `Accept` header; maps Polish `remotePossible` values to `remote`/`hybrid`/`office`                      |
| Jobicy      | Global remote | `dev` industry filter, count 50; leaves `technologies` empty because the API returns industry tags, not actual skills |

**Why no No Fluff Jobs or Pracuj.pl?**
During development, the endpoints I tested for both portals returned HTTP 403 responses to automated requests. Rather than relying on fragile scraping workarounds that would break CI runs, I kept this pipeline limited to stable JSON APIs. Offers from those boards can be added later through a separate flow in the tracker app.

## How it works

1. **Extract (`src/extract.py`, `src/http_client.py`)**
   Fetches offers from each API via a shared `httpx` client (20s timeout, up to 3 retries with exponential backoff starting at 1s). Validates the response shape before saving raw JSON snapshots to `data/raw/`.
2. **Exchange rates (`src/nbp.py`)**
   Downloads mid exchange rates from the NBP Table A API. If NBP is down, the pipeline logs a warning and falls back to `PLN: 1.0`, leaving non-PLN offers without converted values instead of crashing.
3. **Transform (`src/transform.py`)**
   Normalizes experience levels (`intern`, `junior`, `mid`, `senior`), job types, locations, and common tech aliases (e.g. `postgres` -> `postgresql`). Salary amounts are kept in their original currency (`salary_min`, `salary_max`, `salary_currency`), while separate PLN columns store converted monthly equivalents (annual salaries from Remotive, Jobicy, and Solid.jobs are divided by 12).
4. **Load (`src/load.py`)**
   Runs idempotent SQL migrations from `sql/migrations/` and upserts offers into PostgreSQL using a composite unique key `(source, external_id)`, so re-running the pipeline doesn't create duplicates.

## Database schema

Core tables in PostgreSQL:

```text
companies -> job_offers -> offer_technologies <- technologies
```

`sql/init.sql` only runs when PostgreSQL starts with an empty volume. For an existing database, `load_offers()` automatically executes the scripts in `sql/migrations/` before loading data, so any new migration added there should be idempotent.

## Project structure

```text
it-market-etl/
├── .github/
│   └── workflows/
│       └── ci.yml                               # GitHub Actions CI workflow
├── data/
│   └── raw/
│       └── .gitkeep                             # Raw JSON snapshots saved locally (gitignored)
├── sql/
│   ├── migrations/
│   │   └── 001_add_source_and_pln_columns.sql   # Migration for existing DB volumes
│   ├── analytics.sql                            # Ready-to-run summary queries
│   └── init.sql                                 # Schema for a fresh DB volume
├── src/
│   ├── __init__.py
│   ├── config.py                                # API URLs, headers, timeouts, DB settings
│   ├── extract.py                               # Source extractors and registry
│   ├── http_client.py                           # httpx GET helper with retries
│   ├── load.py                                  # Migrations and PostgreSQL upsert
│   ├── main.py                                  # CLI entrypoint
│   ├── nbp.py                                   # NBP Table A FX client
│   └── transform.py                             # Cleaning and normalization
├── tests/
│   ├── __init__.py
│   ├── test_extract.py
│   ├── test_http_client.py
│   ├── test_load.py
│   ├── test_main.py
│   ├── test_nbp.py
│   └── test_transform.py
├── .env.example                                 # Environment variables template
├── .gitignore
├── docker-compose.yml                           # PostgreSQL 17 setup
└── requirements.txt
```

## Setup and running

1. Copy the env template and adjust values if needed:

```bash
# Linux / macOS / Git Bash
cp .env.example .env

# PowerShell
Copy-Item .env.example .env
```

`src/config.py` loads `.env` and builds `DATABASE_URL` (`postgresql+psycopg://...`) from `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_DB` (so you don't need to set `DATABASE_URL` manually).

2. Start PostgreSQL:

```bash
docker compose up -d
```

3. Create a virtual environment and install dependencies:

```bash
python -m venv .venv

# PowerShell
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

If you use `uv`, you can install with `uv pip install -r requirements.txt` and prefix commands with `uv run`.

4. Run the full pipeline:

```bash
python -m src.main
```

Optional CLI flags:

```bash
# Run only one source (remotive, justjoinit, solidjobs, jobicy, or all)
python -m src.main --source solidjobs

# Reprocess the latest local snapshot in data/raw/ for each selected source
# (raises an error if a matching file is missing)
python -m src.main --skip-extract
```

5. Run the queries in `sql/analytics.sql`:

```bash
# Linux / macOS / Git Bash
docker exec -i it_market_postgres psql -U etl_user -d it_market < sql/analytics.sql

# PowerShell
Get-Content sql/analytics.sql | docker exec -i it_market_postgres psql -U etl_user -d it_market
```

To wipe the local database and re-run `sql/init.sql` from scratch:

```bash
docker compose down -v
docker compose up -d
```

## Example output

Sample pipeline run using `--skip-extract` (2026-12-16):

```text
Starting IT Market ETL pipeline (sources=remotive,justjoinit,solidjobs,jobicy, skip_extract=True).
Loaded 32 rates from NBP (effectiveDate=2026-12-16).
Transformed Remotive offers: 12 -> 12 unique records.
Transformed JustJoin.it offers: 10 -> 10 unique records.
Transformed Solid.jobs offers: 1232 -> 1232 unique records.
Transformed Jobicy offers: 50 -> 50 unique records.
Successfully upserted 1304 job offers into PostgreSQL.
ETL pipeline finished in 9.71s. Upserted 1304 offers.
```

Sample output from `sql/analytics.sql` (2026-12-16 snapshot, 1,317 total offers across 177 companies, 97.4% with salary):

| source     | offers | with_salary | with_salary_pct |  avg_pln |
| ---------- | -----: | ----------: | --------------: | -------: |
| solidjobs  |   1232 |        1232 |           100.0 | 21316.40 |
| jobicy     |     50 |          33 |            66.0 | 70209.07 |
| justjoinit |     21 |          11 |            52.4 | 21575.68 |
| remotive   |     14 |           7 |            50.0 | 20487.75 |

Top requested technologies in that same snapshot:

| technology | offers | offers_pct |
| ---------- | -----: | ---------: |
| sql        |    243 |       18.5 |
| python     |    209 |       15.9 |
| jira       |    152 |       11.5 |
| rest       |    143 |       10.9 |
| java       |    140 |       10.6 |
| ci/cd      |    130 |        9.9 |

The higher average for Jobicy reflects mostly US/global senior roles converted from annual USD salaries to monthly PLN.

## Tests, linting, and CI

The test suite covers API extractors and contract checks, HTTP retry/backoff handling, NBP rate parsing and fallback behavior, salary and location normalization edge cases (including single-bound Solid.jobs ranges and Polish `remotePossible` strings), and idempotent database upserts.

```bash
pytest -v
ruff check src tests
```

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request to `main`: it sets up Python 3.13, installs `requirements.txt`, runs `ruff check src tests`, and executes `pytest -v`.

## Known limitations

- Most Polish offers currently come from Solid.jobs, which leans heavily toward mid/senior roles (very few junior or intern listings).
- A few raw offers have `0` as minimum salary, so analytics queries should filter `salary_min_pln > 0` when calculating realistic min/avg stats.
- Jobicy doesn't provide a structured skills list, so tech demand stats only reflect sources that expose tags/skills.
