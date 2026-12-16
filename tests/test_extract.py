from unittest.mock import patch

import pytest

from src.extract import fetch_justjoin_offers, fetch_remotive_offers


@patch("src.extract.get_json_with_retry", return_value={"jobs": [{"id": 1}]})
def test_fetch_remotive_offers_valid(mock_get: object) -> None:
    assert fetch_remotive_offers() == [{"id": 1}]


@patch("src.extract.get_json_with_retry", return_value={"unexpected": []})
def test_fetch_remotive_offers_raises_on_invalid_payload(mock_get: object) -> None:
    with pytest.raises(
        ValueError, match="Unexpected response format from Remotive API"
    ):
        fetch_remotive_offers()


@patch("src.extract.get_json_with_retry", return_value={"data": [{"guid": "a"}]})
def test_fetch_justjoin_offers_valid_wrapped_data(mock_get: object) -> None:
    assert fetch_justjoin_offers() == [{"guid": "a"}]


@patch("src.extract.get_json_with_retry", return_value={"error": "rate_limited"})
def test_fetch_justjoin_offers_raises_on_invalid_payload(mock_get: object) -> None:
    with pytest.raises(
        ValueError, match="Unexpected response format from JustJoin.it API"
    ):
        fetch_justjoin_offers()
