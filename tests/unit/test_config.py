import pytest
from pydantic import ValidationError

from querypilot.config import Settings


def test_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUERYPILOT_APP_NAME", "Test")
    assert Settings(_env_file=None).app_name == "Test"


def test_empty_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUERYPILOT_APP_NAME", "")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_auction_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUERYPILOT_AUCTION_HOST", "db.example")
    monkeypatch.setenv("QUERYPILOT_AUCTION_PORT", "6543")
    monkeypatch.setenv("QUERYPILOT_AUCTION_DATABASE", "market")
    monkeypatch.setenv("QUERYPILOT_AUCTION_SCHEMA", "listings")

    settings = Settings(_env_file=None)

    assert settings.auction_host == "db.example"
    assert settings.auction_port == 6543
    assert settings.auction_database == "market"
    assert settings.auction_schema == "listings"


@pytest.mark.parametrize("port", [1, 65535])
def test_port_boundaries(port: int) -> None:
    assert Settings(_env_file=None, auction_port=port).auction_port == port


@pytest.mark.parametrize("port", ["-1", "0", "65536", "abc", "1.5", ""])
def test_invalid_auction_port(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("QUERYPILOT_AUCTION_PORT", port)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert [issue["loc"] for issue in error.value.errors()] == [("auction_port",)]


@pytest.mark.parametrize(
    "field", ["auction_host", "auction_database", "auction_schema"]
)
@pytest.mark.parametrize("value", ["", "   ", "\t", " \t\n "])
def test_blank_auction_setting(
    monkeypatch: pytest.MonkeyPatch, field: str, value: str
) -> None:
    monkeypatch.setenv(f"QUERYPILOT_{field.upper()}", value)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert [issue["loc"] for issue in error.value.errors()] == [(field,)]
