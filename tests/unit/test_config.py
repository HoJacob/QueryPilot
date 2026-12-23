import pytest
from pydantic import ValidationError

from querypilot.config import Settings


def test_environment_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUERYPILOT_APP_NAME", "Test")
    assert Settings().app_name == "Test"


def test_empty_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUERYPILOT_APP_NAME", "")
    with pytest.raises(ValidationError):
        Settings()
