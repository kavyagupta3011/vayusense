import pytest
import requests

import vault_keys
from vault_keys import get_api_key


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return {"data": {"data": self.data}}


@pytest.fixture(autouse=True)
def no_env_file(monkeypatch):
    # Never read the real .env during tests
    monkeypatch.setattr(vault_keys, "load_dotenv", lambda: None)
    monkeypatch.delenv("PURPLEAIR_API_KEY", raising=False)
    monkeypatch.delenv("VAULT_TOKEN", raising=False)


def test_key_comes_from_vault_when_a_token_is_set(monkeypatch):
    monkeypatch.setenv("VAULT_TOKEN", "test-token")
    monkeypatch.setenv("PURPLEAIR_API_KEY", "from-env")
    seen = {}

    def fake_get(url, headers, timeout):
        seen["url"], seen["token"] = url, headers["X-Vault-Token"]
        return FakeResponse({"purpleair_api_key": "from-vault"})

    monkeypatch.setattr(vault_keys.requests, "get", fake_get)
    assert get_api_key("PURPLEAIR_API_KEY") == "from-vault"
    assert seen["url"].endswith("/v1/secret/data/vayusense/data-apis")
    assert seen["token"] == "test-token"


def test_key_comes_from_env_without_a_token(monkeypatch):
    monkeypatch.setenv("PURPLEAIR_API_KEY", "from-env")

    def must_not_call(*args, **kwargs):
        raise AssertionError("Vault must not be called without a token")

    monkeypatch.setattr(vault_keys.requests, "get", must_not_call)
    assert get_api_key("PURPLEAIR_API_KEY") == "from-env"


def test_env_is_used_when_vault_cannot_be_reached(monkeypatch):
    monkeypatch.setenv("VAULT_TOKEN", "test-token")
    monkeypatch.setenv("PURPLEAIR_API_KEY", "from-env")

    def vault_down(*args, **kwargs):
        raise requests.ConnectionError("connection refused")

    monkeypatch.setattr(vault_keys.requests, "get", vault_down)
    assert get_api_key("PURPLEAIR_API_KEY") == "from-env"


def test_missing_key_stops_the_script():
    with pytest.raises(SystemExit, match="PURPLEAIR_API_KEY is missing"):
        get_api_key("PURPLEAIR_API_KEY")
