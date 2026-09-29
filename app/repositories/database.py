from contextlib import contextmanager
from typing import Iterator
import pyodbc

from app.core.config import settings


def build_connection_string() -> str:
    if settings.db_trusted_connection.lower() in ("yes", "true", "1"):
        return (
            f"DRIVER={{{settings.db_driver}}};"
            f"SERVER={settings.db_server};"
            f"DATABASE={settings.db_database};"
            f"Trusted_Connection=yes;"
            f"TrustServerCertificate={settings.db_trust_server_certificate};"
        )
    return (
        f"DRIVER={{{settings.db_driver}}};"
        f"SERVER={settings.db_server};"
        f"DATABASE={settings.db_database};"
        f"UID={settings.db_user};"
        f"PWD={settings.db_password};"
        f"TrustServerCertificate={settings.db_trust_server_certificate};"
    )


def get_connection() -> pyodbc.Connection:
    return pyodbc.connect(build_connection_string(), timeout=10)


@contextmanager
def db_connection() -> Iterator[pyodbc.Connection]:
    connection = get_connection()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()