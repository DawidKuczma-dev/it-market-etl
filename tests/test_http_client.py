from unittest.mock import MagicMock, patch

import httpx
import pytest

from src.http_client import get_json_with_retry


@patch("src.http_client.time.sleep")
@patch("src.http_client.httpx.Client")
def test_get_json_with_retry_recovers_after_503(
    mock_client_cls: MagicMock,
    mock_sleep: MagicMock,
) -> None:
    retry_resp = MagicMock(status_code=503)
    ok_resp = MagicMock(status_code=200)
    ok_resp.json.return_value = {"ok": True}

    mock_client = mock_client_cls.return_value.__enter__.return_value
    mock_client.get.side_effect = [retry_resp, ok_resp]

    result = get_json_with_retry("https://example.com/api", backoff_factor=0.5)

    assert result == {"ok": True}
    mock_sleep.assert_called_once_with(0.5)
    ok_resp.raise_for_status.assert_called_once()


@patch("src.http_client.time.sleep")
@patch("src.http_client.httpx.Client")
def test_get_json_with_retry_raises_after_max_attempts(
    mock_client_cls: MagicMock,
    mock_sleep: MagicMock,
) -> None:
    mock_client = mock_client_cls.return_value.__enter__.return_value
    mock_client.get.side_effect = httpx.ConnectError("Connection reset")

    with pytest.raises(httpx.ConnectError):
        get_json_with_retry(
            "https://example.com/api",
            max_retries=2,
            backoff_factor=0.1,
        )

    assert mock_sleep.call_count == 1
