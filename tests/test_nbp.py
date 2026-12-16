from unittest.mock import MagicMock, patch

import pytest

from src.nbp import NBP_TABLE_A_URL, convert_to_pln, fetch_nbp_rates


@patch("src.http_client.httpx.Client")
def test_fetch_nbp_rates_parses_table_a(mock_client_cls: MagicMock) -> None:
    mock_response = MagicMock()
    mock_response.json.return_value = [
        {
            "table": "A",
            "effectiveDate": "2026-12-15",
            "rates": [
                {"code": "USD", "mid": 4.05},
                {"code": "EUR", "mid": 4.25},
            ],
        }
    ]
    mock_client = mock_client_cls.return_value.__enter__.return_value
    mock_client.get.return_value = mock_response

    rates = fetch_nbp_rates()

    assert rates == {"PLN": 1.0, "USD": 4.05, "EUR": 4.25}
    assert mock_client_cls.call_args.kwargs["timeout"] == 10.0
    mock_client.get.assert_called_once_with(
        NBP_TABLE_A_URL,
        params={"format": "json"},
    )
    mock_response.raise_for_status.assert_called_once()


@patch("src.http_client.httpx.Client")
def test_fetch_nbp_rates_raises_on_empty_payload(mock_client_cls: MagicMock) -> None:
    mock_response = MagicMock()
    mock_response.json.return_value = []
    mock_client = mock_client_cls.return_value.__enter__.return_value
    mock_client.get.return_value = mock_response

    with pytest.raises(ValueError, match="Unexpected response format"):
        fetch_nbp_rates()


def test_convert_to_pln() -> None:
    rates = {"PLN": 1.0, "USD": 4.05}

    assert convert_to_pln(1000.0, "USD", rates) == 4050.0
    assert convert_to_pln(1000.0, " usd ", rates) == 4050.0
    assert convert_to_pln(15000.0, "PLN", rates) == 15000.0
    assert convert_to_pln(1000.0, "JPY", rates) is None
    assert convert_to_pln(1000.0, "   ", rates) is None
    assert convert_to_pln(None, "USD", rates) is None
    assert convert_to_pln(float("nan"), "USD", rates) is None
    assert convert_to_pln(float("inf"), "USD", rates) is None
