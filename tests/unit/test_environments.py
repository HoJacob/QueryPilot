"""FR-004 server-controlled environment lookup without database access."""

from dataclasses import FrozenInstanceError, replace

import pytest

from querypilot.config import Settings
from querypilot.database.environments import (
    DatabaseEnvironment,
    EnvironmentRegistry,
    UnknownEnvironmentError,
    build_environment_registry,
)

AUCTION = DatabaseEnvironment("auction", "127.0.0.1", 5433, "querypilot_dev", "auction")
BOOKS = DatabaseEnvironment("books", "db.example", 6500, "library", "catalog")


def test_registered_environment() -> None:
    assert EnvironmentRegistry([AUCTION]).resolve("auction") == AUCTION


@pytest.mark.parametrize("environment_id", ["missing", "Auction", "auction ", ""])
def test_unknown_environment(environment_id: str) -> None:
    registry = EnvironmentRegistry([AUCTION])
    with pytest.raises(UnknownEnvironmentError):
        registry.resolve(environment_id)


@pytest.mark.parametrize("environment_id", ["", "   ", "\t", " \t\n "])
def test_registry_rejects_blank_id(environment_id: str) -> None:
    invalid = replace(AUCTION, environment_id=environment_id)
    with pytest.raises(ValueError, match="Environment ID must not be blank"):
        EnvironmentRegistry([BOOKS, invalid])


def test_duplicate_id_with_different_settings() -> None:
    duplicate = DatabaseEnvironment("auction", "other.example", 5432, "other", "sales")
    with pytest.raises(ValueError, match="Duplicate.*auction"):
        EnvironmentRegistry([AUCTION, duplicate])


def test_independent_lookups() -> None:
    registry = EnvironmentRegistry([AUCTION, BOOKS])
    assert registry.resolve("books") == BOOKS
    assert registry.resolve("auction") == AUCTION
    assert registry.resolve("books") == BOOKS


def test_empty_registry_has_no_default() -> None:
    with pytest.raises(UnknownEnvironmentError):
        EnvironmentRegistry([]).resolve("auction")


@pytest.mark.parametrize(
    "field", ["environment_id", "host", "port", "database", "schema"]
)
def test_environment_is_immutable(field: str) -> None:
    with pytest.raises(FrozenInstanceError):
        setattr(AUCTION, field, 5432 if field == "port" else "changed")


def test_default_auction_registry() -> None:
    registry = build_environment_registry(Settings(_env_file=None))
    assert registry.resolve("auction") == AUCTION
    with pytest.raises(UnknownEnvironmentError):
        registry.resolve("books")


def test_explicit_settings_override_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QUERYPILOT_AUCTION_HOST", "ignored.example")
    monkeypatch.setenv("QUERYPILOT_AUCTION_PORT", "5555")
    monkeypatch.setenv("QUERYPILOT_AUCTION_DATABASE", "ignored_db")
    monkeypatch.setenv("QUERYPILOT_AUCTION_SCHEMA", "ignored_schema")
    settings = Settings(
        _env_file=None,
        auction_host="override.example",
        auction_port=6789,
        auction_database="market",
        auction_schema="lots",
    )

    registry = build_environment_registry(settings)

    assert registry.resolve("auction") == DatabaseEnvironment(
        "auction", "override.example", 6789, "market", "lots"
    )
