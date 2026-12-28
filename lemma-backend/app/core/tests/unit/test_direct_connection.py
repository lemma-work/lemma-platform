"""Raw asyncpg connect arguments derived from a SQLAlchemy URL."""

from __future__ import annotations

from app.core.infrastructure.db.direct_connection import asyncpg_connect_kwargs


def test_connect_kwargs_lift_ssl_out_of_the_query_string() -> None:
    """asyncpg takes ssl as an argument; leaving it in the DSN fails to connect."""
    kwargs = asyncpg_connect_kwargs(
        "postgresql+asyncpg://u:p@h:5432/db?ssl=require", application_name="probe"
    )
    assert kwargs["dsn"] == "postgresql://u:p@h:5432/db"
    assert kwargs["ssl"] == "require"
    assert kwargs["server_settings"]["application_name"] == "probe"


def test_connect_kwargs_accept_the_libpq_spelling() -> None:
    kwargs = asyncpg_connect_kwargs(
        "postgresql+asyncpg://u:p@h/db?sslmode=verify-full", application_name="probe"
    )
    assert kwargs["ssl"] == "verify-full"


def test_connect_kwargs_omit_ssl_when_unset() -> None:
    kwargs = asyncpg_connect_kwargs(
        "postgresql+asyncpg://u:p@h/db", application_name="probe"
    )
    assert "ssl" not in kwargs


def test_connect_kwargs_keep_a_unix_socket_host() -> None:
    """Lemma Desktop's Postgres listens on a socket only; losing `?host=` would
    send a listener to localhost:5432 while the pooled engine used the socket."""
    kwargs = asyncpg_connect_kwargs(
        "postgresql+asyncpg://postgres:pw@/lemma?host=/run/lemma/pg&ssl=disable",
        application_name="probe",
    )
    assert kwargs["dsn"] == "postgresql://postgres:pw@/lemma?host=%2Frun%2Flemma%2Fpg"
    assert kwargs["ssl"] == "disable"
