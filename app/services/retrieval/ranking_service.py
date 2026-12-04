# import time
# import logfire
# from flashrank import Ranker, RerankRequest

# # Lazy initialization - Ranker is loaded on first use to ensure logfire.configure() has run
# _ranker = None


# def _get_ranker() -> Ranker:
#     """
#     Initializes the FlashRank engine lazily. 
#     FlashRank uses a local ONNX model (ms-marco-MiniLM-L-6-v2) for ultra-fast reranking.
#     """
#     global _ranker
#     if _ranker is None:
#         logfire.info("🧠 Initializing FlashRank Model (TinyBERT) locally...")
#         try:
#             # We use a specific cache directory to avoid permission issues in production
#             _ranker = Ranker(cache_dir="/tmp/flashrank")
#         except Exception:
#             _ranker = Ranker()
#     return _ranker



# def rerank_documents(query: str, documents: list[str], top_n: int = 5) -> list[str]:
#     """
#     Refines retrieval results by re-scoring documents against the query semantically.
    
#     Why FlashRank? 
#     Standard vector search (Cosine Similarity) is fast but mathematically "fuzzy."
#     FlashRank uses a Cross-Encoder approach which is much more precise but usually slow.
#     FlashRank solves this by using highly optimized, quantized ONNX models locally.
#     """
#     if not documents:
#         return []

#     start_time = time.time()
#     logfire.info(f"📡 [Reranker] Sending {len(documents)} docs to FlashRank Cross-Encoder...")

#     try:
#         ranker = _get_ranker()
        
#         # FlashRank expects a list of dictionaries with 'id' and 'text'
#         passages = [
#             {"id": i, "text": doc}
#             for i, doc in enumerate(documents)
#         ]

#         request = RerankRequest(query=query, passages=passages)
#         results = ranker.rerank(request)
        
#         # Results are returned sorted by highest semantic score first
#         reranked_docs = []
#         for res in results[:top_n]:
#             reranked_docs.append(res['text'])

#         duration = time.time() - start_time
#         top_score = results[0]['score'] if results else 'N/A'
#         logfire.info(f"✅ [Reranker] Done in {duration:.2f}s. Top semantic score: {top_score}")
        
#         return reranked_docs

#     except Exception as e:
#         logfire.error(f"❌ [Reranker] Semantic Reranking Failed: {e}")
#         # Fallback to the original Qdrant order to ensure the user still gets an answer
#         return documents[:top_n]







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
