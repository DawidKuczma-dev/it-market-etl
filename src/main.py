import argparse
import logging
import time

from src.extract import run_extract
from src.load import load_offers
from src.transform import run_transform

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def run_pipeline(skip_extract: bool = False) -> int:
    """Execute the full ETL pipeline: Extract -> Transform -> Load."""
    start_time = time.perf_counter()
    logger.info("Starting IT Market ETL pipeline (skip_extract=%s).", skip_extract)

    if skip_extract:
        cleaned_df = run_transform()
    else:
        raw_file = run_extract()
        cleaned_df = run_transform(file_path=raw_file)

    loaded_count = load_offers(cleaned_df)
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
        help="Skip API extraction and process the latest local raw JSON file.",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    run_pipeline(skip_extract=args.skip_extract)


if __name__ == "__main__":
    main()
