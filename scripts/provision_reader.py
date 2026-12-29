"""One-off PostgreSQL 17 administration. Never imported by the application."""

import argparse
import os
from pathlib import Path

import psycopg

Connection = psycopg.Connection[tuple[object, ...]]
ROLE_SQL = Path(__file__).resolve().parents[1] / "database/roles/querypilot_reader.sql"
TARGETS = {"test": (5434, "querypilot_test"), "dev": (5433, "querypilot_dev")}


def credentials(target: str) -> tuple[str, str]:
    admin_key, reader_key = {
        "test": ("QUERYPILOT_TEST_PASSWORD", "QUERYPILOT_TEST_READER_PASSWORD"),
        "dev": ("POSTGRES_PASSWORD", "QUERYPILOT_READER_PASSWORD"),
    }[target]
    admin, reader = os.getenv(admin_key, ""), os.getenv(reader_key, "")
    if not admin.strip() or not reader.strip() or admin == reader:
        raise ValueError(f"Set distinct credentials in {admin_key} and {reader_key}")
    return admin, reader


def check_target(db: Connection, target: str) -> None:
    port, name = TARGETS[target]
    info = db.info
    if (
        (info.host, info.hostaddr, info.port, info.dbname, info.user)
        != ("127.0.0.1", "127.0.0.1", port, name, name)
        or info.server_version // 10000 != 17
        or not db.pgconn.used_password
    ):
        raise ValueError("Unexpected administrative connection")
    identity = db.execute("""
        SELECT current_database(), current_user, session_user, inet_server_port(),
               pg_catalog.pg_get_userbyid(datdba)
        FROM pg_catalog.pg_database WHERE datname=current_database()
    """).fetchone()
    if identity != (name, name, name, 5432, name):
        raise ValueError("Unexpected database or owner")


def provision(db: Connection, target: str) -> None:
    """Caller controls the enclosing transaction when loading a test dataset."""
    _, password = credentials(target)
    with db.transaction():
        check_target(db, target)
        db.execute("SET LOCAL search_path = pg_catalog")
        db.execute(ROLE_SQL.read_text())
        if db.execute(
            "SELECT current_setting('querypilot.created_reader')::boolean"
        ).fetchone() == (True,):
            db.execute("SET LOCAL password_encryption = 'scram-sha-256'")
            # libpq generates the verifier locally. Never interpolate the secret.
            db.pgconn.change_password(b"querypilot_reader", password.encode())
        if db.execute("""
            SELECT rolpassword LIKE 'SCRAM-SHA-256$%' FROM pg_authid
            WHERE rolname='querypilot_reader'
        """).fetchone() != (True,):
            raise ValueError("Expected a SCRAM credential")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=TARGETS)
    target = parser.parse_args().target
    port, name = TARGETS[target]
    admin, reader = credentials(target)
    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=port,
        dbname=name,
        user=name,
        password=admin,
        require_auth="scram-sha-256",
        connect_timeout=5,
        options="-c search_path=pg_catalog",
    ) as db:
        provision(db, target)
    # A second session can authenticate only after the owner commits.
    with psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=port,
        dbname=name,
        user="querypilot_reader",
        password=reader,
        require_auth="scram-sha-256",
        connect_timeout=5,
    ) as verified:
        if verified.execute("SELECT current_database(), current_user").fetchone() != (
            name,
            "querypilot_reader",
        ):
            raise ValueError("Unexpected reader session")
    print("Reader privileges and login verified")


if __name__ == "__main__":
    main()
