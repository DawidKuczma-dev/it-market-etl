from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pandas as pd
import pytest

from src.main import main, parse_args, run_pipeline


@patch("src.main.load_offers", return_value=2)
@patch("src.main.run_transform")
@patch("src.main.run_extract")
@patch("src.main.fetch_nbp_rates", return_value={"PLN": 1.0, "USD": 4.0})
def test_run_pipeline_full_flow(
    mock_nbp: MagicMock,
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    remotive_path = Path("data/raw/remotive_jobs_test.json")
    justjoin_path = Path("data/raw/justjoinit_jobs_test.json")
    mock_extract.return_value = {
        "remotive": remotive_path,
        "justjoinit": justjoin_path,
    }
    mock_transform.side_effect = [
        pd.DataFrame([{"source": "remotive", "external_id": "1"}]),
        pd.DataFrame([{"source": "justjoinit", "external_id": "2"}]),
    ]

    result = run_pipeline(skip_extract=False, source="all")

    assert result == 2
    mock_nbp.assert_called_once_with()
    mock_extract.assert_called_once_with(source="all")
    assert mock_transform.call_count == 2
    mock_transform.assert_any_call(
        file_path=remotive_path,
        source="remotive",
        fx_rates={"PLN": 1.0, "USD": 4.0},
    )
    mock_transform.assert_any_call(
        file_path=justjoin_path,
        source="justjoinit",
        fx_rates={"PLN": 1.0, "USD": 4.0},
    )
    loaded_df = mock_load.call_args[0][0]
    assert len(loaded_df) == 2


@patch("src.main.load_offers", return_value=3)
@patch("src.main.run_transform")
@patch("src.main.run_extract")
@patch("src.main.fetch_nbp_rates", return_value={"PLN": 1.0})
def test_run_pipeline_skip_extract_single_source(
    mock_nbp: MagicMock,
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    fake_df = pd.DataFrame([{"source": "justjoinit", "external_id": "2"}])
    mock_transform.return_value = fake_df

    result = run_pipeline(skip_extract=True, source="justjoinit")

    assert result == 3
    mock_extract.assert_not_called()
    mock_transform.assert_called_once_with(
        file_path=None,
        source="justjoinit",
        fx_rates={"PLN": 1.0},
    )
    mock_load.assert_called_once()
    pd.testing.assert_frame_equal(mock_load.call_args[0][0], fake_df)


@patch("src.main.load_offers", return_value=1)
@patch("src.main.run_transform")
@patch("src.main.run_extract")
@patch("src.main.fetch_nbp_rates", side_effect=httpx.HTTPError("NBP unavailable"))
def test_run_pipeline_falls_back_when_nbp_fails(
    mock_nbp: MagicMock,
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    mock_transform.return_value = pd.DataFrame([{"external_id": "1"}])

    run_pipeline(skip_extract=True, source="remotive")

    mock_transform.assert_called_once_with(
        file_path=None,
        source="remotive",
        fx_rates={"PLN": 1.0},
    )


@patch("src.main.load_offers")
@patch("src.main.run_transform")
@patch("src.main.run_extract", side_effect=RuntimeError("API unavailable"))
@patch("src.main.fetch_nbp_rates", return_value={"PLN": 1.0})
def test_run_pipeline_aborts_before_load_on_extract_error(
    mock_nbp: MagicMock,
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    with pytest.raises(RuntimeError, match="API unavailable"):
        run_pipeline(skip_extract=False)

    mock_transform.assert_not_called()
    mock_load.assert_not_called()


def test_parse_args() -> None:
    default_args = parse_args([])
    assert default_args.skip_extract is False
    assert default_args.source == "all"

    custom_args = parse_args(["--skip-extract", "--source", "justjoinit"])
    assert custom_args.skip_extract is True
    assert custom_args.source == "justjoinit"


@patch("src.main.run_pipeline", return_value=7)
def test_main_cli_entrypoint(
    mock_run_pipeline: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "sys.argv", ["prog", "--skip-extract", "--source", "justjoinit"]
    )
    main()
    mock_run_pipeline.assert_called_once_with(
        skip_extract=True,
        source="justjoinit",
    )
