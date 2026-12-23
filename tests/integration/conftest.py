import os
from collections.abc import Iterator

import psycopg
import pytest


@pytest.fixture
def database() -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    password = os.getenv("QUERYPILOT_TEST_PASSWORD")
    if not password:
        pytest.fail("Set QUERYPILOT_TEST_PASSWORD explicitly for integration tests")

    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=5434,
        dbname="querypilot_test",
        user="querypilot_test",
        password=password,
        connect_timeout=5,
        options="-c default_transaction_read_only=on",
    ) as connection:
        yield connection
    assert connection.closed
