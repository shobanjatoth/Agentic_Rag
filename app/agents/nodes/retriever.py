# import logfire
# from app.agents.state import AgentState
# from app.services.retrieval.qdrant_service import search_enterprise_knowledge
# from app.services.retrieval.ranking_service import rerank_documents

# def retrieve_node(state: AgentState):
#     """
#     Performs vector search and semantic reranking for technical queries.
#     """
#     query = state["current_query"]
    
    
#     # Standard Retrieval Logic
#     with logfire.span("🔍 Knowledge Retrieval"):
#         logfire.info(f"Searching Qdrant for: {query}")
#         raw_results = search_enterprise_knowledge(query, limit=15)
#         logfire.info(f"Retrieved {len(raw_results)} candidates from Vector DB")
        
#         doc_contents = [doc['content'] for doc in raw_results]
        
#         with logfire.span("⚖️ Semantic Reranking"):
#             reranked_contents = rerank_documents(query, doc_contents, top_n=5)
#             logfire.info("Reranking complete. Kept top 5 most relevant chunks.")
            
#         formatted_docs = [f"CONTENT: {doc}" for doc in reranked_contents]
    
#     return {
#         "documents": formatted_docs,
#         "status": f"Found technical context.",
#         "plan": state["plan"] + ["Context Retrieved"]
#     }









import logging

from app.agents.state import AgentState
from app.services.retrieval.qdrant_service import search_enterprise_knowledge
from app.services.retrieval.ranking_service import rerank_documents


logger = logging.getLogger(__name__)


def retrieve_node(state: AgentState):
    """
    Performs vector search using Qdrant and semantic
    reranking using FlashRank for technical queries.
    """

    query = state["current_query"]

    try:
        # ------------------------------------------
        # 1. Vector retrieval from Qdrant
        # ------------------------------------------

        logger.info(
            "Starting knowledge retrieval for query: %s",
            query,
        )

        raw_results = search_enterprise_knowledge(
            query,
            limit=15,
        )

        logger.info(
            "Retrieved %d candidates from Qdrant.",
            len(raw_results),
        )

        if not raw_results:
            logger.warning(
                "No relevant documents found in Qdrant."
            )

            return {
                "documents": [],
                "status": "No relevant technical context found.",
                "plan": state.get("plan", []) + [
                    "Retrieval: No documents found"
                ],
            }

        # ------------------------------------------
        # 2. Extract document contents
        # ------------------------------------------

        doc_contents = [
            doc["content"]
            for doc in raw_results
            if doc.get("content")
        ]

        if not doc_contents:
            logger.warning(
                "Qdrant returned results without document content."
            )

            return {
                "documents": [],
                "status": "No document content available.",
                "plan": state.get("plan", []) + [
                    "Retrieval: Empty document content"
                ],
            }

        # ------------------------------------------
        # 3. Semantic reranking using FlashRank
        # ------------------------------------------

        logger.info(
            "Starting FlashRank reranking for %d documents.",
            len(doc_contents),
        )

        reranked_contents = rerank_documents(
            query=query,
            documents=doc_contents,
            top_n=5,
        )

        logger.info(
            "Reranking completed. Selected %d documents.",
            len(reranked_contents),
        )

        # ------------------------------------------
        # 4. Format retrieved context
        # ------------------------------------------

        formatted_docs = [
            f"CONTENT: {doc}"
            for doc in reranked_contents
        ]

        # ------------------------------------------
        # 5. Update LangGraph state
        # ------------------------------------------

        return {
            "documents": formatted_docs,
            "status": "Technical context retrieved successfully.",
            "plan": state.get("plan", []) + [
                "Vector Retrieval: Top 15 candidates",
                "Semantic Reranking: Top 5 selected",
                "Context Retrieved",
            ],
        }

    except Exception:
        logger.exception(
            "Knowledge retrieval or reranking failed."
        )
        raise
