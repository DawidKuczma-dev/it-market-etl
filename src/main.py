import argparse
import logging
import time

import httpx
import pandas as pd

from src.extract import SUPPORTED_SOURCES, run_extract
from src.load import load_offers
from src.nbp import fetch_nbp_rates
from src.transform import run_transform

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def run_pipeline(skip_extract: bool = False, source: str = "all") -> int:
    start_time = time.perf_counter()
    sources = SUPPORTED_SOURCES if source == "all" else (source,)
    logger.info(
        "Starting IT Market ETL pipeline (sources=%s, skip_extract=%s).",
        ",".join(sources),
        skip_extract,
    )

    try:
        fx_rates = fetch_nbp_rates()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Could not fetch NBP rates (%s); skipping PLN conversion.", exc)
        fx_rates = {"PLN": 1.0}

    extracted_files = {} if skip_extract else run_extract(source=source)

    frames: list[pd.DataFrame] = []
    for src in sources:
        raw_file = extracted_files.get(src)
        df = run_transform(file_path=raw_file, source=src, fx_rates=fx_rates)
        if not df.empty:
            frames.append(df)

    combined_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    loaded_count = load_offers(combined_df)
    elapsed = time.perf_counter() - start_time

    logger.info(
        "ETL pipeline finished in %.2fs. Upserted %d offers.",
        elapsed,
        loaded_count,
    )
    return loaded_count


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the IT Market ETL pipeline.")
    parser.add_argument(
        "--skip-extract",
        action="store_true",
        help="Skip API extraction and process the latest local raw JSON files.",
    )
    parser.add_argument(
        "--source",
        choices=["all", *SUPPORTED_SOURCES],
        default="all",
        help="Job board source to process (default: all).",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    run_pipeline(skip_extract=args.skip_extract, source=args.source)


if __name__ == "__main__":
    main()
