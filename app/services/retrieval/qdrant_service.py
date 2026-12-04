# import logfire
# from qdrant_client import QdrantClient
# from qdrant_client.http import models
# from app.config import settings
# from app.services.retrieval.embedding import get_embedding_model, embed_query


# # Initialize Qdrant Client
# client = QdrantClient(
#     url=settings.QDRANT_URL,
#     api_key=settings.QDRANT_API_KEY
# )

# def search_enterprise_knowledge(query: str, limit: int = 8):
#     """
#     Performs a high-precision search in the enterprise knowledge base.
#     Uses the modern query_points interface.
#     """
#     try:
#         query_vector = embed_query(query)

#         # Using query_points - the modern standard for Qdrant
#         response = client.query_points(
#             collection_name=settings.QDRANT_COLLECTION,
#             query=query_vector,
#             limit=limit,
#             with_payload=True # JSON
#         )

#         results = []
#         for res in response.points:
#             results.append({
#                 "content": res.payload.get("text", ""),
#                 "source": res.payload.get("source", "Unknown"),
#                 "score": res.score
#             })
        
#         return results
#     except Exception as e:
#         logfire.error(f"❌ Qdrant Search Failed: {e}")
#         return []






import logging

from qdrant_client import QdrantClient
from app.config import settings
from app.services.retrieval.embedding import embed_query

logger = logging.getLogger(__name__)

# Initialize Qdrant Cloud client
client = QdrantClient(
    url=settings.QDRANT_URL,
    api_key=settings.QDRANT_API_KEY
)


def search_enterprise_knowledge(query: str, limit: int = 8):
    """
    Performs semantic search in the enterprise knowledge base
    using Cohere embeddings and Qdrant Cloud.
    """
    try:
        if not query or not query.strip():
            return []

        query_vector = embed_query(query)

        response = client.query_points(
            collection_name=settings.QDRANT_COLLECTION,
            query=query_vector,
            limit=limit,
            with_payload=True
        )

        results = []

        for point in response.points:
            payload = point.payload or {}

            results.append({
                "content": payload.get("text", ""),
                "source": payload.get("source", "Unknown"),
                "score": point.score
            })

        return results

    except Exception:
        logger.exception("Qdrant search failed")
        return []

