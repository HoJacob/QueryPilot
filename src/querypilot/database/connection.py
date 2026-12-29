# Connect our backend to PostgreSQL, just makes a read based connection

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg  # communicates with PostgreSQL

from querypilot.config import Settings  # provides the password
from querypilot.database.environments import DatabaseEnvironment


class DatabaseConnectionError(RuntimeError):
    """Raised when a database connection cannot be established or verified."""

    pass


# Querypilot_reader connection, this opens the connection
def _connect(
    environment: DatabaseEnvironment,
    settings: Settings,
) -> psycopg.Connection[tuple[object, ...]]:
    if settings.reader_password is None:
        raise DatabaseConnectionError("Reader password is required")

    password = settings.reader_password.get_secret_value()
    if not password.strip():
        raise DatabaseConnectionError("Reader password must not be blank")
    # Pin loopback in libpq even when PGHOSTADDR is present in the process.
    return psycopg.connect(
        hostaddr=environment.host if environment.host == "127.0.0.1" else None,
        host=environment.host,
        port=environment.port,
        dbname=environment.database,
        user="querypilot_reader",
        password=password,
        connect_timeout=5,
        require_auth="scram-sha-256",
        options=(
            "-c default_transaction_read_only=on "  # make it default read only access
            "-c statement_timeout=10000 "  # cancel a statement if it takes too long
            "-c lock_timeout=2000"  # Limit lock waits
        ),
    )


# Verify that our connection has everything that we want
def _verify_connection(
    connection: psycopg.Connection[tuple[object, ...]],
    environment: DatabaseEnvironment,
) -> None:
    result = connection.execute(
        """
        SELECT
            current_database(),
            session_user,
            current_user,
            current_setting('transaction_read_only'),
            (SELECT setting FROM pg_catalog.pg_settings
             WHERE name = 'statement_timeout'),
            (SELECT setting FROM pg_catalog.pg_settings
             WHERE name = 'lock_timeout'),
            pg_catalog.current_schemas(true)::text[]
        """
    ).fetchone()

    expected = (
        environment.database,
        "querypilot_reader",
        "querypilot_reader",
        "on",
        "10000",
        "2000",
        ["pg_catalog", environment.schema],
    )

    if result != expected:
        raise DatabaseConnectionError("Database connection verification failed")


# Opens it, lends it to you and closes when you're finished
@contextmanager
def open_connection(
    environment: DatabaseEnvironment,
    settings: Settings,
) -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    try:
        connection = _connect(environment, settings)
    except psycopg.OperationalError as exc:
        raise DatabaseConnectionError(
            "Unable to establish database connection"
        ) from exc

    try:
        try:
            _verify_connection(connection, environment)
        except psycopg.OperationalError as exc:
            raise DatabaseConnectionError(
                "Unable to verify database connection"
            ) from exc

        yield connection
    finally:
        connection.close()
