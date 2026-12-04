# import os
# import logfire

# _pool = None


# def get_db_pool():
#     """
#     Returns a psycopg3 ConnectionPool for LangGraph PostgresSaver.

#     Connection strategy:
#       - Cloud Run:  DB_HOST = /cloudsql/<connection_name>  (Unix socket via mounted volume)
#       - Local dev:  DB_HOST = localhost or IP              (TCP)

#     Returns None if any required env var is missing — callers fall back to MemorySaver.
#     """
#     global _pool
#     if _pool is not None:
#         return _pool

#     db_host = os.getenv("DB_HOST")
#     db_user = os.getenv("DB_USER")
#     db_pass = os.getenv("DB_PASS")
#     db_name = os.getenv("DB_NAME")

#     if not all([db_host, db_user, db_pass, db_name]):
#         logfire.info("ℹ️ DB env vars not set — Postgres pool skipped")
#         return None

#     try:
#         from psycopg_pool import ConnectionPool

#         # Unix socket path (Cloud Run): /cloudsql/project:region:instance
#         # TCP host (local dev): localhost or IP address
#         conninfo = (
#             f"host={db_host} dbname={db_name} user={db_user} password={db_pass}"
#         )

#         _pool = ConnectionPool(conninfo, min_size=1, max_size=5, open=True)
#         logfire.info("✅ Postgres connection pool initialized")
#         return _pool

#     except Exception as e:
#         logfire.error(f"❌ Postgres pool init failed: {e}")
#         return None





import logging

from app.config import settings


logger = logging.getLogger(__name__)

_pool = None


def get_db_pool():
    """
    Returns a Psycopg 3 ConnectionPool for Neon PostgreSQL.

    Uses DATABASE_URL from application settings.

    Returns None if the database URL is missing or
    the connection pool cannot be initialized.
    """

    global _pool

    if _pool is not None:
        return _pool

    database_url = settings.DATABASE_URL

    if not database_url:
        logger.warning(
            "DATABASE_URL is not configured. "
            "PostgreSQL connection pool skipped."
        )
        return None

    try:
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=5,
            open=True,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
            },
        )

        # Verify that the database is reachable.
        with _pool.connection() as connection:
            connection.execute("SELECT 1")

        logger.info(
            "Neon PostgreSQL connection pool initialized."
        )

        return _pool

    except Exception:
        logger.exception(
            "Neon PostgreSQL connection pool initialization failed."
        )

        if _pool is not None:
            _pool.close()
            _pool = None

        return None


def close_db_pool():
    """
    Close the PostgreSQL connection pool during shutdown.
    """

    global _pool

    if _pool is not None:
        _pool.close()
        _pool = None

        logger.info(
            "Neon PostgreSQL connection pool closed."
        )
