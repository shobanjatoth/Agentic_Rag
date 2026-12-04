# """
# GCS persistence for eval runs.
# Saves results to GCP_PROCESSED_BUCKET under the eval-results/ prefix.
# Silently skips if GCP_PROCESSED_BUCKET is not set (local dev without GCS).
# """

# import os
# import json
# import logfire
# from datetime import datetime, timezone

# BUCKET  = os.getenv("GCP_PROCESSED_BUCKET")
# PREFIX  = "eval-results/"


# def _client():
#     from google.cloud import storage
#     return storage.Client()


# def save_eval_run(metric_results: dict, label: str = "") -> str | None:
#     """
#     Serialises metric DataFrames to JSON and uploads to GCS.
#     Returns the GCS URI on success, None if BUCKET is not configured.
#     """
#     if not BUCKET:
#         logfire.warning("GCP_PROCESSED_BUCKET not set — skipping GCS save.")
#         return None

#     timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
#     blob_path = f"{PREFIX}{timestamp}.json"

#     payload = {
#         "timestamp": timestamp,
#         "label":     label or timestamp,
#         "averages":  {
#             key: round(float(df[key].mean()), 3)
#             for key, df in metric_results.items()
#         },
#         "per_question": {
#             key: df.to_dict(orient="records")
#             for key, df in metric_results.items()
#         },
#     }

#     try:
#         client  = _client()
#         bucket  = client.bucket(BUCKET)
#         blob    = bucket.blob(blob_path)
#         blob.upload_from_string(
#             json.dumps(payload, indent=2),
#             content_type="application/json",
#         )
#         uri = f"gs://{BUCKET}/{blob_path}"
#         logfire.info(f"✅ Eval run saved to {uri}")
#         return uri
#     except Exception as e:
#         logfire.error(f"❌ Failed to save eval run: {e}")
#         return None


# def list_eval_runs() -> list[dict]:
#     """
#     Returns all past eval runs from GCS sorted newest-first.
#     Each entry: {path, timestamp, label, averages}
#     """
#     if not BUCKET:
#         return []
#     try:
#         client  = _client()
#         bucket  = client.bucket(BUCKET)
#         blobs   = list(bucket.list_blobs(prefix=PREFIX))
#         runs    = []
#         for blob in blobs:
#             if not blob.name.endswith(".json"):
#                 continue
#             try:
#                 data = json.loads(blob.download_as_string())
#                 runs.append({
#                     "path":      blob.name,
#                     "timestamp": data.get("timestamp", blob.name),
#                     "label":     data.get("label", blob.name),
#                     "averages":  data.get("averages", {}),
#                 })
#             except Exception:
#                 continue
#         return sorted(runs, key=lambda x: x["timestamp"], reverse=True)
#     except Exception as e:
#         logfire.error(f"❌ Failed to list eval runs: {e}")
#         return []


# def load_eval_run(path: str) -> dict | None:
#     """Downloads and returns a specific eval run JSON from GCS."""
#     if not BUCKET:
#         return None
#     try:
#         client = _client()
#         bucket = client.bucket(BUCKET)
#         blob   = bucket.blob(path)
#         return json.loads(blob.download_as_string())
#     except Exception as e:
#         logfire.error(f"❌ Failed to load eval run {path}: {e}")
#         return None
















import os
import logging
import json
import math

import pandas as pd
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb

logger = logging.getLogger(__name__)

_pool = None

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS eval_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    label TEXT NOT NULL,
    averages JSONB NOT NULL DEFAULT '{}'::jsonb,
    per_question JSONB NOT NULL DEFAULT '{}'::jsonb
);
"""


def _get_pool():
    """Create or return the shared Neon PostgreSQL connection pool."""
    global _pool

    if _pool is not None:
        return _pool

    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL is not configured.")

    _pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=5,
        open=True,
        kwargs={"connect_timeout": 10},
    )

    logger.info("Neon PostgreSQL connection pool initialized.")

    return _pool


def _ensure_table():
    """Create evaluation history table if it does not exist."""
    pool = _get_pool()

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_TABLE_SQL)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_eval_runs_created_at
                ON eval_runs (created_at DESC);
            """)


def _build_payload(metric_results: dict, label: str) -> dict:
    """Convert metric DataFrames into JSON-compatible data."""
    averages = {}
    per_question = {}

    for key, df in metric_results.items():
        if not isinstance(df, pd.DataFrame):
            raise TypeError(
                f"Expected DataFrame for metric '{key}'."
            )

        if key not in df.columns:
            raise ValueError(
                f"Metric column '{key}' missing from results."
            )

        mean_value = df[key].mean()

        averages[key] = (
            round(float(mean_value), 3)
            if pd.notna(mean_value)
            and math.isfinite(float(mean_value))
            else None
        )

        per_question[key] = json.loads(
            df.to_json(orient="records")
        )

    return {
        "label": label or "Evaluation Run",
        "averages": averages,
        "per_question": per_question,
    }


def save_eval_run(metric_results: dict, label: str = "") -> str | None:
    """Save evaluation results to Neon PostgreSQL."""
    try:
        _ensure_table()
        payload = _build_payload(metric_results, label)

        pool = _get_pool()

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO eval_runs
                        (label, averages, per_question)
                    VALUES (%s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        payload["label"],
                        Jsonb(payload["averages"]),
                        Jsonb(payload["per_question"]),
                    ),
                )

                run_id = cur.fetchone()[0]

        logger.info(
            "Evaluation run saved to Neon. ID: %s",
            run_id,
        )

        return str(run_id)

    except Exception:
        logger.exception("Failed to save evaluation run.")
        return None


def list_eval_runs() -> list[dict]:
    """Return evaluation history, newest first."""
    try:
        _ensure_table()
        pool = _get_pool()

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT id, created_at, label, averages
                    FROM eval_runs
                    ORDER BY created_at DESC;
                """)

                rows = cur.fetchall()

        return [
            {
                "id": run_id,
                "path": str(run_id),
                "timestamp": created_at.isoformat(),
                "label": label,
                "averages": averages or {},
            }
            for run_id, created_at, label, averages in rows
        ]

    except Exception:
        logger.exception("Failed to retrieve evaluation history.")
        return []


def load_eval_run(path: str) -> dict | None:
    """Load one evaluation run using its database ID."""
    try:
        run_id = int(path)

        _ensure_table()
        pool = _get_pool()

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, created_at, label, averages, per_question
                    FROM eval_runs
                    WHERE id = %s;
                    """,
                    (run_id,),
                )

                row = cur.fetchone()

        if row is None:
            return None

        db_id, created_at, label, averages, per_question = row

        return {
            "id": db_id,
            "timestamp": created_at.isoformat(),
            "label": label,
            "averages": averages or {},
            "per_question": per_question or {},
        }

    except Exception:
        logger.exception("Failed to load evaluation run %s.", path)
        return None
