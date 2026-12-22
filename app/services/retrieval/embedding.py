
# import cohere
# from app.config import settings

# _client = None
# BATCH_SIZE = 50


# def get_embedding_client():
#     global _client

#     if _client is None:
#         if not settings.COHERE_API_KEY:
#             raise ValueError("COHERE_API_KEY is missing.")

#         _client = cohere.ClientV2(
#             api_key=settings.COHERE_API_KEY
#         )

#     return _client


# def embed_query(query: str) -> list[float]:
#     if not query or not query.strip():
#         raise ValueError("Query cannot be empty.")

#     client = get_embedding_client()

#     response = client.embed(
#         model=settings.COHERE_EMBED_MODEL,
#         texts=[query],
#         input_type="search_query",
#         output_dimension=settings.COHERE_EMBEDDING_DIMENSION,
#         embedding_types=["float"],
#     )

#     return response.embeddings.float[0]


# def embed_texts(texts: list[str]) -> list[list[float]]:
#     if not texts:
#         return []

#     client = get_embedding_client()
#     all_embeddings = []

#     for i in range(0, len(texts), BATCH_SIZE):
#         batch = texts[i:i + BATCH_SIZE]

#         response = client.embed(
#             model=settings.COHERE_EMBED_MODEL,
#             texts=batch,
#             input_type="search_document",
#             output_dimension=settings.COHERE_EMBEDDING_DIMENSION,
#             embedding_types=["float"],
#         )

#         all_embeddings.extend(response.embeddings.float)

#     return all_embeddings


















import logging
import threading
from typing import List, Optional

import cohere

from app.config import settings

logger = logging.getLogger(__name__)

_client: Optional[cohere.ClientV2] = None
_client_lock = threading.Lock()
BATCH_SIZE = 50


def _get_model_name() -> str:
    model = getattr(settings, "COHERE_EMBED_MODEL", None) or "embed-v4.0"
    return str(model).strip()


def _get_output_dimension() -> Optional[int]:
    dim = getattr(settings, "COHERE_EMBEDDING_DIMENSION", None)
    if dim is None or str(dim).strip() == "":
        return None
    return int(dim)


def get_embedding_client() -> cohere.ClientV2:
    global _client

    if _client is not None:
        return _client

    with _client_lock:
        if _client is not None:
            return _client

        api_key = getattr(settings, "COHERE_API_KEY", None)
        if not api_key:
            raise ValueError("COHERE_API_KEY is missing.")

        _client = cohere.ClientV2(api_key=api_key)
        logger.info(
            "Initialized Cohere embedding client (model=%s, dimension=%s)",
            _get_model_name(),
            _get_output_dimension() or "default",
        )
        return _client


def embed_query(query: str) -> List[float]:
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    client = get_embedding_client()
    kwargs = {
        "model": _get_model_name(),
        "texts": [query.strip()],
        "input_type": "search_query",
        "embedding_types": ["float"],
    }
    output_dim = _get_output_dimension()
    if output_dim is not None:
        kwargs["output_dimension"] = output_dim

    response = client.embed(**kwargs)
    return [float(x) for x in response.embeddings.float[0]]


def embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []

    non_empty_indices = [idx for idx, t in enumerate(texts) if t and t.strip()]
    if not non_empty_indices:
        raise ValueError("All texts in the input list are empty or whitespace.")

    clean_texts = [texts[idx].strip() for idx in non_empty_indices]
    client = get_embedding_client()
    output_dim = _get_output_dimension()
    embedded_clean: List[List[float]] = []

    for start in range(0, len(clean_texts), BATCH_SIZE):
        batch = clean_texts[start : start + BATCH_SIZE]
        kwargs = {
            "model": _get_model_name(),
            "texts": batch,
            "input_type": "search_document",
            "embedding_types": ["float"],
        }
        if output_dim is not None:
            kwargs["output_dimension"] = output_dim

        response = client.embed(**kwargs)
        embedded_clean.extend(
            [[float(x) for x in vec] for vec in response.embeddings.float]
        )

    if len(non_empty_indices) == len(texts):
        return embedded_clean

    # Reconstruct full-length list with zero-vectors for any skipped blank entries
    dim = len(embedded_clean[0]) if embedded_clean else (output_dim or 0)
    results: List[List[float]] = [[0.0] * dim for _ in range(len(texts))]
    for orig_idx, vec in zip(non_empty_indices, embedded_clean):
        results[orig_idx] = vec
    return results