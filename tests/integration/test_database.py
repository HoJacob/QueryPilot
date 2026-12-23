import psycopg
import pytest

pytestmark = pytest.mark.integration


def test_database(database: psycopg.Connection[tuple[object, ...]]) -> None:
    assert database.info.server_version // 10000 == 17
    assert database.execute("SELECT current_database(), current_user").fetchone() == (
        "querypilot_test",
        "querypilot_test",
    )
    assert database.execute("SELECT 1").fetchone() == (1,)
