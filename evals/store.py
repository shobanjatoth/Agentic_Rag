
"""
Evaluation run persistence using Neon PostgreSQL.

DATABASE_URL is used for the Neon PostgreSQL connection.
Local JSON storage is retained only as a fallback when Neon is
not configured or a database operation fails.
"""

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any

import pandas as pd
from psycopg_pool import ConnectionPool

from app.config import settings


logger = logging.getLogger(__name__)

# ---------------------------------------------------------
# PostgreSQL connection
# ---------------------------------------------------------

_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()


def _get_database_url() -> str | None:
    return getattr(settings, "DATABASE_URL", None) or os.getenv("DATABASE_URL")


def _get_pg_pool() -> ConnectionPool | None:
    """
    Create and reuse a Neon PostgreSQL connection pool.
    No GCP database dependencies are used.
    """
    global _pool

    database_url = _get_database_url()

    if not database_url:
        logger.warning("DATABASE_URL is not configured. Neon storage is unavailable.")
        return None

    if _pool is not None:
        return _pool

    with _pool_lock:
        if _pool is not None:
            return _pool

        try:
            _pool = ConnectionPool(
                conninfo=database_url,
                min_size=1,
                max_size=5,
                timeout=15,
                open=False,
            )
            _pool.open(wait=True, timeout=15)
            logger.info("Neon PostgreSQL connection pool initialized.")
            return _pool

        except Exception:
            logger.exception("Failed to initialize Neon PostgreSQL connection pool.")
            _pool = None
            return None


# ---------------------------------------------------------
# Database schema
# ---------------------------------------------------------

TABLE_DDL = """
CREATE TABLE IF NOT EXISTS eval_runs (
    run_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    label TEXT NOT NULL,
    averages JSONB NOT NULL,
    per_question JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

MIGRATE_SQL = """
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS run_id TEXT;
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS timestamp TEXT;
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS label TEXT;
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS averages JSONB;
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS per_question JSONB;
ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ
    NOT NULL DEFAULT NOW();
"""


def _ensure_table(pool: ConnectionPool) -> None:
    with pool.connection(timeout=15.0) as conn:
        conn.execute(TABLE_DDL)
        conn.execute(MIGRATE_SQL)

        # Populate IDs for older records if necessary.
        conn.execute(
            """
            UPDATE eval_runs
            SET run_id = COALESCE(
                NULLIF(run_id, ''),
                COALESCE(timestamp, 'run') || '_' ||
                substr(md5(ctid::text), 1, 10)
            )
            WHERE run_id IS NULL OR run_id = ''
            """
        )

        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS eval_runs_run_id_uidx
            ON eval_runs (run_id)
            """
        )


# ---------------------------------------------------------
# Local fallback configuration
# ---------------------------------------------------------

def _get_local_eval_dir() -> Path:
    eval_dir = getattr(settings, "EVAL_STORAGE_DIR", None)

    if isinstance(eval_dir, Path):
        return eval_dir

    if eval_dir:
        return Path(str(eval_dir))

    return Path("storage/evaluations")


# ---------------------------------------------------------
# Metric serialization
# ---------------------------------------------------------

def _compute_averages(
    metric_results: dict[str, pd.DataFrame],
) -> dict[str, float | None]:
    """
    Calculate metric averages.

    None means the metric was unavailable or could not be calculated.
    It must not be represented as zero.
    """
    averages: dict[str, float | None] = {}

    for key, df in metric_results.items():
        if df is None or df.empty or key not in df.columns:
            averages[key] = None
            continue

        series = pd.to_numeric(df[key], errors="coerce").dropna()

        if series.empty:
            averages[key] = None
        else:
            averages[key] = round(float(series.mean()), 3)

    return averages


def _compute_per_question(
    metric_results: dict[str, pd.DataFrame],
) -> dict[str, list[dict[str, Any]]]:
    """
    Convert DataFrames into JSON-compatible records.
    Pandas converts missing and non-finite values to JSON null.
    """
    per_question: dict[str, list[dict[str, Any]]] = {}

    for key, df in metric_results.items():
        if df is None or df.empty:
            per_question[key] = []
            continue

        try:
            records = json.loads(
                df.to_json(
                    orient="records",
                    date_format="iso",
                )
            )
            per_question[key] = records

        except Exception:
            logger.exception(
                "Failed to serialize metric DataFrame: %s", key
            )
            per_question[key] = []

    return per_question


# ---------------------------------------------------------
# Local JSON persistence
# ---------------------------------------------------------

def _save_local_run(run_id: str, payload: dict[str, Any]) -> str:
    eval_dir = _get_local_eval_dir()
    eval_dir.mkdir(parents=True, exist_ok=True)

    file_path = eval_dir / f"{run_id}.json"

    file_path.write_text(
        json.dumps(payload, indent=2, allow_nan=False),
        encoding="utf-8",
    )

    return str(file_path)


# ---------------------------------------------------------
# Save evaluation run
# ---------------------------------------------------------

def save_eval_run(
    metric_results: dict[str, pd.DataFrame],
    label: str = "",
) -> str | None:
    """
    Save evaluation results to Neon PostgreSQL.

    Local JSON is used as a fallback if Neon is unavailable.
    Returns the raw run ID for Neon records or the local file path.
    """
    now = datetime.now(timezone.utc)

    timestamp = now.strftime("%Y-%m-%dT%H-%M-%S")
    run_id = f"{timestamp}_{int(now.timestamp() * 1000)}"

    run_label = label.strip() if label and label.strip() else timestamp

    payload: dict[str, Any] = {
        "run_id": run_id,
        "timestamp": timestamp,
        "label": run_label,
        "averages": _compute_averages(metric_results),
        "per_question": _compute_per_question(metric_results),
    }

    pool = _get_pg_pool()

    if pool is not None:
        try:
            _ensure_table(pool)

            with pool.connection(timeout=15.0) as conn:
                conn.execute(
                    """
                    INSERT INTO eval_runs (
                        run_id,
                        timestamp,
                        label,
                        averages,
                        per_question
                    )
                    VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)

                    ON CONFLICT (run_id) DO UPDATE SET
                        timestamp = EXCLUDED.timestamp,
                        label = EXCLUDED.label,
                        averages = EXCLUDED.averages,
                        per_question = EXCLUDED.per_question
                    """,
                    (
                        run_id,
                        timestamp,
                        run_label,
                        json.dumps(
                            payload["averages"],
                            allow_nan=False,
                        ),
                        json.dumps(
                            payload["per_question"],
                            allow_nan=False,
                        ),
                    ),
                )

            logger.info("Evaluation run saved to Neon: %s", run_id)
            return run_id

        except Exception:
            logger.exception(
                "Failed to save evaluation run to Neon. "
                "Attempting local fallback."
            )

    try:
        local_path = _save_local_run(run_id, payload)
        logger.info("Evaluation run saved locally: %s", local_path)
        return local_path

    except Exception:
        logger.exception("Failed to save evaluation run locally.")
        return None


# ---------------------------------------------------------
# List evaluation runs
# ---------------------------------------------------------

def list_eval_runs() -> list[dict[str, Any]]:
    """
    Return evaluation runs, newest first.
    Reads Neon records and also includes local fallback records.
    """
    runs_by_id: dict[str, dict[str, Any]] = {}

    pool = _get_pg_pool()

    if pool is not None:
        try:
            _ensure_table(pool)

            with pool.connection(timeout=15.0) as conn:
                rows = conn.execute(
                    """
                    SELECT run_id, timestamp, label, averages
                    FROM eval_runs
                    WHERE run_id IS NOT NULL
                    ORDER BY created_at DESC, timestamp DESC NULLS LAST
                    """
                ).fetchall()

            for run_id, ts, lbl, avg in rows:
                averages = (
                    avg
                    if isinstance(avg, dict)
                    else json.loads(avg or "{}")
                )

                runs_by_id[str(run_id)] = {
                    "path": str(run_id),
                    "timestamp": ts or "",
                    "label": lbl or str(run_id),
                    "averages": averages,
                }

        except Exception:
            logger.exception("Failed to list evaluation runs from Neon.")

    # Include local fallback records.
    eval_dir = _get_local_eval_dir()

    if eval_dir.exists() and eval_dir.is_dir():
        for json_file in sorted(
            eval_dir.glob("*.json"),
            reverse=True,
        ):
            try:
                data = json.loads(
                    json_file.read_text(encoding="utf-8")
                )

                run_id = str(data.get("run_id") or json_file.stem)

                if run_id not in runs_by_id:
                    runs_by_id[run_id] = {
                        "path": str(json_file),
                        "timestamp": data.get(
                            "timestamp",
                            json_file.stem,
                        ),
                        "label": data.get(
                            "label",
                            json_file.stem,
                        ),
                        "averages": data.get("averages", {}),
                    }

            except Exception:
                logger.warning(
                    "Skipping corrupt local evaluation file: %s",
                    json_file,
                    exc_info=True,
                )

    return sorted(
        runs_by_id.values(),
        key=lambda item: str(item.get("timestamp", "")),
        reverse=True,
    )


# ---------------------------------------------------------
# Load evaluation run
# ---------------------------------------------------------

def _normalize_run_id(path: str) -> str:
    """
    Accept both raw run IDs and older neon:// URI references.
    """
    prefix = "neon://eval_runs/"

    if path.startswith(prefix):
        return path[len(prefix):]

    return path


def load_eval_run(path: str) -> dict[str, Any] | None:
    """
    Load an evaluation run from Neon or local JSON storage.
    """
    if not path:
        return None

    normalized_path = _normalize_run_id(path)

    pool = _get_pg_pool()

    if pool is not None:
        try:
            _ensure_table(pool)

            with pool.connection(timeout=15.0) as conn:
                row = conn.execute(
                    """
                    SELECT
                        run_id,
                        timestamp,
                        label,
                        averages,
                        per_question
                    FROM eval_runs
                    WHERE run_id = %s
                    """,
                    (normalized_path,),
                ).fetchone()

            if row is not None:
                run_id, ts, lbl, avg, per_q = row

                return {
                    "run_id": run_id,
                    "timestamp": ts,
                    "label": lbl,
                    "averages": (
                        avg
                        if isinstance(avg, dict)
                        else json.loads(avg or "{}")
                    ),
                    "per_question": (
                        per_q
                        if isinstance(per_q, dict)
                        else json.loads(per_q or "{}")
                    ),
                }

        except Exception:
            logger.exception(
                "Failed to load evaluation run from Neon: %s",
                normalized_path,
            )

    # Local fallback.
    local_path = Path(normalized_path)

    if local_path.exists() and local_path.is_file():
        try:
            return json.loads(
                local_path.read_text(encoding="utf-8")
            )

        except Exception:
            logger.exception(
                "Failed to load local evaluation run: %s",
                local_path,
            )

    return None
