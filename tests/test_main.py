from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.main import main, parse_args, run_pipeline


@patch("src.main.load_offers", return_value=5)
@patch("src.main.run_transform")
@patch("src.main.run_extract")
def test_run_pipeline_full_flow(
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    fake_path = Path("data/raw/remotive_jobs_test.json")
    fake_df = pd.DataFrame([{"external_id": "1"}])
    mock_extract.return_value = fake_path
    mock_transform.return_value = fake_df

    result = run_pipeline(skip_extract=False)

    assert result == 5
    mock_extract.assert_called_once_with()
    mock_transform.assert_called_once_with(file_path=fake_path)
    mock_load.assert_called_once_with(fake_df)


@patch("src.main.load_offers", return_value=3)
@patch("src.main.run_transform")
@patch("src.main.run_extract")
def test_run_pipeline_skip_extract(
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    fake_df = pd.DataFrame([{"external_id": "2"}])
    mock_transform.return_value = fake_df

    result = run_pipeline(skip_extract=True)

    assert result == 3
    mock_extract.assert_not_called()
    mock_transform.assert_called_once_with()
    mock_load.assert_called_once_with(fake_df)


def test_parse_args() -> None:
    assert parse_args([]).skip_extract is False
    assert parse_args(["--skip-extract"]).skip_extract is True


@patch("src.main.load_offers")
@patch("src.main.run_transform")
@patch("src.main.run_extract", side_effect=RuntimeError("API unavailable"))
def test_run_pipeline_aborts_before_load_on_extract_error(
    mock_extract: MagicMock,
    mock_transform: MagicMock,
    mock_load: MagicMock,
) -> None:
    with pytest.raises(RuntimeError, match="API unavailable"):
        run_pipeline(skip_extract=False)

    mock_transform.assert_not_called()
    mock_load.assert_not_called()


@patch("src.main.run_pipeline", return_value=7)
def test_main_cli_entrypoint(
    mock_run_pipeline: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["prog", "--skip-extract"])
    main()
    mock_run_pipeline.assert_called_once_with(skip_extract=True)
