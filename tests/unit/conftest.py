from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from querypilot.config import Settings
from querypilot.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    # ok so this creates a default application for each of our tests
    settings = Settings(app_name="QueryPilot", _env_file=None)
    app = create_app(settings)

    with TestClient(app) as test_client:
        yield test_client
