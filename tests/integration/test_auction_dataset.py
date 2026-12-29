"""FR-004 managed auction baseline. Never commit initialization writes."""

import hashlib
from pathlib import Path
from time import perf_counter

import psycopg
import pytest
from psycopg import sql

pytestmark = pytest.mark.integration
DATASET = Path(__file__).resolve().parents[2] / "datasets" / "auction"
# Review changes to these trusted setup scripts before refreshing their hashes.
SCRIPTS = {
    "schema.sql": "bead3cd4f55b0a1bab9bdaa630b060dfece75d1f65d80871e8ebc6bcd2b1f7ac",
    "seed.sql": "83305ede6d8eb0cb8a02360a6f932f66c1b1a0393be491e0b8a8178a16c922e8",
}
COUNTS = {
    "users": 10000,
    "categories": 100,
    "items": 100000,
    "item_categories": 200000,
    "bids": 500000,
}
Connection = psycopg.Connection[tuple[object, ...]]


def check_target(db: Connection) -> None:
    info = db.info
    if (info.host, info.hostaddr, info.port, info.dbname, info.user) != (
        "127.0.0.1",
        "127.0.0.1",
        5434,
        "querypilot_test",
        "querypilot_test",
    ) or info.server_version // 10000 != 17:
        pytest.fail("Refusing initialization outside the dedicated test instance")
    identity = db.execute(
        "SELECT current_database(), current_user, session_user, "
        "inet_server_port(), to_regnamespace('auction') IS NULL"
    ).fetchone()
    if identity != (
        "querypilot_test",
        "querypilot_test",
        "querypilot_test",
        5432,
        True,
    ):
        pytest.fail("Unexpected test database identity or existing auction schema")
    db.rollback()


def verify_data(db: Connection) -> None:
    assert {
        key: value
        for key, value in db.execute(
            "SELECT status, count(*) FROM auction.items GROUP BY status"
        ).fetchall()
    } == {"closed": 70000, "active": 20000, "scheduled": 5000, "cancelled": 5000}
    assert db.execute("""
        SELECT count(*) FILTER (WHERE seller_id <= 100),
               count(*) FILTER (WHERE seller_id BETWEEN 101 AND 1000),
               count(*) FILTER (WHERE seller_id > 1000), count(DISTINCT seller_id),
               count(*) FILTER (WHERE reserve_price IS NULL)
        FROM auction.items
    """).fetchone() == (30000, 40500, 29500, 5500, 66667)
    assert {
        key: value
        for key, value in db.execute("""
        SELECT n, count(*) FROM (
            SELECT i.item_id, count(b.bid_id) n FROM auction.items i
            LEFT JOIN auction.bids b USING (item_id) GROUP BY i.item_id
        ) AS counts GROUP BY n
    """).fetchall()
    } == {40: 5000, 8: 25000, 3: 20000, 2: 20000, 0: 30000}
    assert db.execute("""
        SELECT count(*) FROM (
            SELECT item_id FROM auction.item_categories GROUP BY item_id
            HAVING count(DISTINCT category_id) = 2
        ) AS pairs
    """).fetchone() == (100000,)
    assert db.execute("""
        SELECT count(*) FROM (
            SELECT *, lag(amount) OVER (PARTITION BY item_id ORDER BY placed_at) prev
            FROM auction.bids
        ) b JOIN auction.items i USING (item_id)
        WHERE bidder_id = seller_id OR amount <= starting_price OR amount <= prev
           OR placed_at NOT BETWEEN starts_at AND ends_at
           OR placed_at >= '2025-01-01 00:00+00' OR status IN ('scheduled','cancelled')
    """).fetchone() == (0,)
    # Check mixing in consecutive physical blocks, independent of scan plan.
    assert db.execute("""
        WITH activity AS (
            SELECT item_id, count(*) AS n FROM auction.bids GROUP BY item_id
        ), blocks AS (
            SELECT (row_number() OVER (ORDER BY i.ctid) - 1) / 1000 AS block,
                   seller_id, status, coalesce(n, 0) AS bids
            FROM auction.items i LEFT JOIN activity USING (item_id)
        )
        SELECT min(sellers) > 300, min(states), min(levels) FROM (
            SELECT block, count(DISTINCT seller_id) sellers,
                   count(DISTINCT status) states, count(DISTINCT bids) levels
            FROM blocks GROUP BY block
        ) spread
    """).fetchone() == (True, 4, 5)
    assert db.execute("""
        WITH blocks AS (
            SELECT (row_number() OVER (ORDER BY ctid) - 1) / 1000 AS block,
                   category_id FROM auction.item_categories
        )
        SELECT min(categories) > 90 FROM (
            SELECT block, count(DISTINCT category_id) categories
            FROM blocks GROUP BY block
        ) spread
    """).fetchone() == (True,)
    # All five references are enforced during the load.
    assert db.execute("""
        SELECT count(*) FROM pg_constraint WHERE connamespace='auction'::regnamespace
        AND contype='f' AND convalidated
    """).fetchone() == (5,)
    assert db.execute("""
        SELECT count(*), count(*) FILTER (WHERE indisprimary),
               count(*) FILTER (WHERE NOT indisunique OR
                   pg_get_indexdef(indexrelid) LIKE '%seller_id%')
        FROM pg_index JOIN pg_class ON oid=indrelid
        WHERE relnamespace='auction'::regnamespace
    """).fetchone() == (7, 5, 0)
    assert db.execute("""
        SELECT count(DISTINCT tablename) FROM pg_stats WHERE schemaname='auction'
    """).fetchone() == (5,)
    assert db.execute("""
        SELECT count(*) FROM pg_namespace n JOIN pg_class c ON c.relnamespace=n.oid
        WHERE n.nspname='auction' AND c.relkind='r' AND (
          EXISTS (SELECT FROM aclexplode(n.nspacl) WHERE grantee=0)
          OR EXISTS (SELECT FROM aclexplode(c.relacl) WHERE grantee=0))
    """).fetchone() == (0,)


def fingerprints(db: Connection) -> dict[str, str]:
    results = {}
    for name, expected in COUNTS.items():
        table = sql.Identifier("auction", name)
        assert db.execute(
            sql.SQL("SELECT count(*) FROM {}").format(table)
        ).fetchone() == (expected,)
        digest = hashlib.sha256()
        with db.cursor().copy(
            sql.SQL("COPY (SELECT * FROM {} ORDER BY 1, 2) TO STDOUT").format(table)
        ) as rows:
            for row in rows:
                digest.update(row)
        results[name] = digest.hexdigest()
    return results


def dataset_scripts() -> list[str]:
    scripts = []
    for filename, expected in SCRIPTS.items():
        content = (DATASET / filename).read_bytes()
        if hashlib.sha256(content).hexdigest() != expected:
            pytest.fail(f"Review changed dataset script before executing {filename}")
        scripts.append(content.decode())

    return scripts


def test_auction_baseline(database: Connection) -> None:
    scripts = dataset_scripts()
    runs = []
    for run in (1, 2):
        check_target(database)
        with database.transaction(force_rollback=True):
            database.execute("SET TRANSACTION READ WRITE")
            start = perf_counter()
            for script in scripts:
                database.execute(script)
            print(f"Auction load {run}: {perf_counter() - start:.3f}s")
            verify_data(database)
            with pytest.raises(psycopg.errors.DuplicateSchema), database.transaction():
                database.execute(scripts[0])
            runs.append(fingerprints(database))
    assert runs[0] == runs[1]
    check_target(database)
