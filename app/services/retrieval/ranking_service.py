

import time
import logging

from flashrank import Ranker, RerankRequest
from app.config import settings

logger = logging.getLogger(__name__)

# Lazy initialization
_ranker = None


def _get_ranker() -> Ranker:
    """
    Initializes the FlashRank engine lazily.
    Uses a local ONNX model for document reranking.
    """
    global _ranker

    if _ranker is None:
        logger.info("Initializing FlashRank model locally...")

        try:
            _ranker = Ranker(
                model_name=settings.FLASHRANK_MODEL,
                cache_dir="/tmp/flashrank"
            )
        except Exception:
            logger.exception(
                "FlashRank initialization with custom cache failed. "
                "Trying default configuration."
            )
            _ranker = Ranker(model_name=settings.FLASHRANK_MODEL)

    return _ranker


def rerank_documents(
    query: str,
    documents: list[str],
    top_n: int = 5
) -> list[str]:
    """
    Re-scores retrieved documents against the query using
    FlashRank's local cross-encoder model.

    Falls back to the original retrieval order if reranking fails.
    """
    if not documents:
        return []

    if not query or not query.strip():
        return documents[:top_n]

    start_time = time.time()

    logger.info(
        "Sending %d documents to FlashRank for reranking...",
        len(documents)
    )

    try:
        ranker = _get_ranker()

        passages = [
            {"id": index, "text": document}
            for index, document in enumerate(documents)
        ]

        request = RerankRequest(
            query=query,
            passages=passages
        )

        results = ranker.rerank(request)

        reranked_docs = [
            result["text"]
            for result in results[:top_n]
        ]

        duration = time.time() - start_time
        top_score = results[0]["score"] if results else "N/A"

        logger.info(
            "Reranking completed in %.2f seconds. Top score: %s",
            duration,
            top_score
        )

        return reranked_docs

    except Exception:
        logger.exception("FlashRank reranking failed")

        # Preserve original Qdrant retrieval order
        return documents[:top_n]
