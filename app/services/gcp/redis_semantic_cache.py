
import hashlib
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional

import numpy as np
import redis

from app.config import settings


logger = logging.getLogger(__name__)

KEY_PREFIX = "sem_cache:"
BATCH_SIZE = 50

_client: Optional[redis.Redis] = None
_client_lock = threading.Lock()


# --------------------------------------------------
# 1. Configuration
# --------------------------------------------------

def _is_cache_enabled() -> bool:

    value = getattr(
        settings,
        "USE_SEMANTIC_CACHE",
        False,
    )

    if isinstance(value, bool):
        return value

    return str(value).strip().lower() == "true"


def _get_distance_threshold() -> float:

    value = getattr(
        settings,
        "CACHE_DISTANCE_THRESHOLD",
        os.getenv("CACHE_DISTANCE_THRESHOLD", "0.15"),
    )

    threshold = float(value)

    if not 0.0 <= threshold <= 2.0:
        raise ValueError(
            "CACHE_DISTANCE_THRESHOLD must be between 0 and 2."
        )

    return threshold


def _get_cache_ttl() -> int:

    value = getattr(
        settings,
        "CACHE_TTL_SECONDS",
        os.getenv("CACHE_TTL_SECONDS", "3600"),
    )

    ttl = int(value)

    if ttl <= 0:
        raise ValueError(
            "CACHE_TTL_SECONDS must be greater than zero."
        )

    return ttl


def _get_redis_url() -> Optional[str]:

    return (
        getattr(settings, "REDIS_URL", None)
        or os.getenv("REDIS_URL")
    )


# --------------------------------------------------
# 2. Redis connection
# --------------------------------------------------

def _get_client() -> redis.Redis:
    """
    Initialize a thread-safe Redis connection.
    """

    global _client

    if _client is not None:
        return _client

    with _client_lock:

        if _client is not None:
            return _client

        redis_url = _get_redis_url()

        if not redis_url:
            raise ValueError(
                "REDIS_URL is not configured."
            )

        client = redis.from_url(
            redis_url,
            socket_connect_timeout=5,
            socket_timeout=5,
            decode_responses=True,
        )

        client.ping()

        _client = client

        logger.info(
            "Successfully connected to Upstash Redis."
        )

        return _client


# --------------------------------------------------
# 3. Conversation namespace
# --------------------------------------------------

def _get_namespace_prefix(
    namespace: Optional[str] = None,
) -> str:
    """
    Generate an isolated Redis key prefix for each conversation.
    """

    if not namespace:
        return KEY_PREFIX

    namespace_hash = hashlib.sha256(
        namespace.encode("utf-8")
    ).hexdigest()[:16]

    return f"{KEY_PREFIX}{namespace_hash}:"


# --------------------------------------------------
# 4. Cosine distance
# --------------------------------------------------

def _cosine_distance(
    a: Any,
    b: Any,
) -> float:
    """
    Calculate cosine distance between two embeddings.
    """

    try:

        vec_a = np.asarray(
            a,
            dtype=np.float32,
        )

        vec_b = np.asarray(
            b,
            dtype=np.float32,
        )

        if (
            vec_a.ndim != 1
            or vec_b.ndim != 1
            or vec_a.shape != vec_b.shape
        ):
            return 1.0

        if (
            not np.all(np.isfinite(vec_a))
            or not np.all(np.isfinite(vec_b))
        ):
            return 1.0

        norm_a = float(np.linalg.norm(vec_a))
        norm_b = float(np.linalg.norm(vec_b))

        if norm_a == 0.0 or norm_b == 0.0:
            return 1.0

        similarity = float(
            np.dot(vec_a, vec_b) / (norm_a * norm_b)
        )

        similarity = max(
            -1.0,
            min(1.0, similarity),
        )

        return 1.0 - similarity

    except (ValueError, TypeError):
        logger.warning(
            "Invalid embedding encountered during cosine comparison."
        )

        return 1.0


# --------------------------------------------------
# 5. Semantic cache lookup
# --------------------------------------------------

def check_cache(
    query: str,
    namespace: Optional[str] = None,
) -> Optional[str]:
    """
    Find a semantically similar cached answer.

    Searches only within the specified conversation namespace.
    """

    if (
        not _is_cache_enabled()
        or not query
        or not query.strip()
    ):
        return None

    try:

        from app.services.retrieval.embedding import embed_query

        clean_query = query.strip()

        client = _get_client()

        query_embedding = embed_query(clean_query)

        if not query_embedding:
            return None

        threshold = _get_distance_threshold()

        key_prefix = _get_namespace_prefix(namespace)

        # Search only keys belonging to this namespace.
        keys: List[str] = list(
            client.scan_iter(
                match=f"{key_prefix}*",
                count=100,
            )
        )

        if not keys:
            logger.info("Semantic cache MISS.")
            return None

        best_answer = None
        best_distance = threshold

        # Process Redis entries in batches.
        for index in range(0, len(keys), BATCH_SIZE):

            batch_keys = keys[
                index:index + BATCH_SIZE
            ]

            raw_values = client.mget(batch_keys)

            for raw in raw_values:

                if not raw:
                    continue

                try:

                    entry: Dict[str, Any] = json.loads(raw)

                    cached_embedding = entry.get(
                        "embedding"
                    )

                    cached_answer = entry.get(
                        "answer"
                    )

                    if (
                        cached_embedding is None
                        or not isinstance(cached_answer, str)
                        or not cached_answer.strip()
                    ):
                        continue

                    distance = _cosine_distance(
                        query_embedding,
                        cached_embedding,
                    )

                    if distance < best_distance:

                        best_distance = distance
                        best_answer = cached_answer

                except (
                    ValueError,
                    TypeError,
                ):

                    logger.warning(
                        "Skipping invalid Redis cache entry."
                    )

                    continue

        if best_answer is not None:

            logger.info(
                "Semantic cache HIT | distance=%.4f | threshold=%.4f",
                best_distance,
                threshold,
            )

            return best_answer

        logger.info("Semantic cache MISS.")

        return None

    except Exception:

        logger.exception(
            "Semantic cache lookup failed."
        )

        return None


# --------------------------------------------------
# 6. Save semantic cache
# --------------------------------------------------

def set_cache(
    query: str,
    answer: str,
    namespace: Optional[str] = None,
) -> None:
    """
    Generate a query embedding and save the answer in Redis.
    """

    if (
        not _is_cache_enabled()
        or not query
        or not query.strip()
        or not answer
        or not answer.strip()
    ):
        return

    try:

        from app.services.retrieval.embedding import embed_query

        clean_query = query.strip()

        client = _get_client()

        embedding = embed_query(clean_query)

        if not embedding:
            logger.warning(
                "Could not generate embedding for cache entry."
            )

            return

        ttl = _get_cache_ttl()

        entry = {
            "query": clean_query,
            "answer": answer,
            "embedding": embedding,
        }

        query_hash = hashlib.sha256(
            clean_query.encode("utf-8")
        ).hexdigest()

        key_prefix = _get_namespace_prefix(namespace)

        key = f"{key_prefix}{query_hash}"

        client.set(
            key,
            json.dumps(entry),
            ex=ttl,
        )

        logger.info(
            "Semantic cache saved | query=%s",
            clean_query[:60],
        )

    except Exception:

        logger.exception(
            "Semantic cache save failed."
        )
