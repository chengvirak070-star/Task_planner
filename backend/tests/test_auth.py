"""NFR-08: every Mini App request is checked with Telegram initData (HMAC-SHA256, bot token, 24 h)."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.auth import InitDataError, verify_init_data
from tests.conftest import TEST_TOKEN, init_data_for


def test_NFR08_valid_init_data_accepted() -> None:
    user = verify_init_data(init_data_for(42, "Dara"), TEST_TOKEN)
    assert user.id == 42 and user.name == "Dara"


def test_NFR08_tampered_init_data_rejected() -> None:
    forged = init_data_for(42).replace("%22id%22%3A42", "%22id%22%3A43")
    assert forged != init_data_for(42)
    with pytest.raises(InitDataError, match="signature"):
        verify_init_data(forged, TEST_TOKEN)


def test_NFR08_other_bot_token_rejected() -> None:
    with pytest.raises(InitDataError, match="signature"):
        verify_init_data(init_data_for(42), "999:OTHER")


def test_NFR08_older_than_24h_rejected() -> None:
    old = init_data_for(42, auth_date=int(time.time()) - 24 * 3600 - 5)
    with pytest.raises(InitDataError, match="expired"):
        verify_init_data(old, TEST_TOKEN)


def test_NFR08_just_under_24h_accepted() -> None:
    recent = init_data_for(42, auth_date=int(time.time()) - 24 * 3600 + 60)
    assert verify_init_data(recent, TEST_TOKEN).id == 42


def test_NFR08_future_auth_date_rejected() -> None:
    future = init_data_for(42, auth_date=int(time.time()) + 3600)
    with pytest.raises(InitDataError, match="future"):
        verify_init_data(future, TEST_TOKEN)


def test_NFR08_missing_hash_rejected() -> None:
    with pytest.raises(InitDataError):
        verify_init_data("auth_date=1&user=%7B%22id%22%3A1%7D", TEST_TOKEN)


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer abc"}, {"Authorization": "tma not-real-init-data"}],
)
def test_NFR08_api_rejects_bad_auth(client: TestClient, headers: dict[str, str]) -> None:
    for path in ("/me", "/tasks", "/subjects", "/tasks/counts"):
        assert client.get(path, headers=headers).status_code == 401


def test_FR01_first_open_signs_in_and_creates_user(client: TestClient, me: dict[str, str]) -> None:
    first = client.get("/me", headers=me)
    second = client.get("/me", headers=me)
    assert first.status_code == 200
    assert first.json()["telegram_id"] == 1001
    assert first.json()["name"] == "Dara"
    assert first.json()["id"] == second.json()["id"]
