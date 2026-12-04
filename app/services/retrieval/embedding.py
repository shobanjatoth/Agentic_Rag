
import cohere
from app.config import settings

_client = None
BATCH_SIZE = 50


def get_embedding_client():
    global _client

    if _client is None:
        if not settings.COHERE_API_KEY:
            raise ValueError("COHERE_API_KEY is missing.")

        _client = cohere.ClientV2(
            api_key=settings.COHERE_API_KEY
        )

    return _client


def embed_query(query: str) -> list[float]:
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    client = get_embedding_client()

    response = client.embed(
        model=settings.COHERE_EMBED_MODEL,
        texts=[query],
        input_type="search_query",
        output_dimension=settings.COHERE_EMBEDDING_DIMENSION,
        embedding_types=["float"],
    )

    return response.embeddings.float[0]


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []

    client = get_embedding_client()
    all_embeddings = []

    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i:i + BATCH_SIZE]

        response = client.embed(
            model=settings.COHERE_EMBED_MODEL,
            texts=batch,
            input_type="search_document",
            output_dimension=settings.COHERE_EMBEDDING_DIMENSION,
            embedding_types=["float"],
        )

        all_embeddings.extend(response.embeddings.float)

    return all_embeddings


