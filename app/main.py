
# import logging
# from contextlib import asynccontextmanager

# from fastapi import FastAPI, HTTPException
# from fastapi.responses import Response
# from pydantic import BaseModel, Field

# from app.agents.graph import rag_agent
# from app.config import settings
# from app.guardrails import initialize_rails, guard


# # --------------------------------------------------
# # Logging and application state
# # --------------------------------------------------

# logging.basicConfig(
#     level=logging.INFO,
#     format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
# )

# logger = logging.getLogger(__name__)

# rails_initialized = False

# # Shared namespace because this application uses one shared
# # enterprise knowledge base. Use tenant-specific namespaces
# # if separate customers have separate knowledge bases.
# CACHE_NAMESPACE = "enterprise_rag"


# # --------------------------------------------------
# # Application lifecycle
# # --------------------------------------------------

# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     global rails_initialized

#     logger.info("Initializing Enterprise RAG API...")

#     try:
#         initialize_rails()
#         rails_initialized = True
#         logger.info("NeMo Guardrails initialized successfully.")

#     except Exception:
#         logger.exception("NeMo Guardrails initialization failed.")
#         raise

#     yield

#     rails_initialized = False
#     logger.info("Enterprise RAG API shutting down.")


# # --------------------------------------------------
# # FastAPI application
# # --------------------------------------------------

# app = FastAPI(
#     title="Enterprise RAG API",
#     description="LangGraph-based Enterprise RAG API with NeMo Guardrails.",
#     version="1.0.0",
#     lifespan=lifespan,
# )


# # --------------------------------------------------
# # Request schema
# # --------------------------------------------------

# class QueryRequest(BaseModel):
#     q: str = Field(
#         ...,
#         min_length=1,
#         description="User question",
#     )

#     thread_id: str = Field(
#         ...,
#         min_length=1,
#         description="Unique conversation identifier",
#     )


# # --------------------------------------------------
# # Semantic cache helpers
# # --------------------------------------------------

# def get_cached_answer(cache_query: str, namespace: str):
#     """
#     Retrieve a semantically similar answer from Redis.

#     Cache errors must never interrupt the RAG pipeline.
#     """

#     try:
#         from app.services.gcp.redis_semantic_cache import check_cache

#         return check_cache(
#             cache_query,
#             namespace=namespace,
#         )

#     except Exception:
#         logger.exception("Semantic cache lookup failed.")
#         return None


# def save_cached_answer(
#     cache_query: str,
#     answer: str,
#     namespace: str,
# ):
#     """
#     Save a query and its answer in Redis.
#     """

#     try:
#         from app.services.gcp.redis_semantic_cache import set_cache

#         set_cache(
#             cache_query,
#             answer,
#             namespace=namespace,
#         )

#     except Exception:
#         logger.exception("Failed to save answer in semantic cache.")


# # --------------------------------------------------
# # Conversation history check
# # --------------------------------------------------

# def has_previous_messages(config: dict) -> bool:
#     """
#     Check whether the conversation already contains messages.

#     Semantic cache is only checked for a new conversation.
#     """

#     try:
#         snapshot = rag_agent.get_state(config)

#         if not snapshot or not snapshot.values:
#             return False

#         messages = snapshot.values.get("messages", [])

#         return bool(messages)

#     except Exception:
#         logger.exception(
#             "Could not inspect conversation history. "
#             "Skipping semantic cache for safety."
#         )

#         # If history cannot be checked, do not use the cache.
#         return True


# # --------------------------------------------------
# # Record cached conversation turn
# # --------------------------------------------------

# def record_cached_turn(
#     config: dict,
#     question: str,
#     answer: str,
# ):
#     """
#     Store a cache-served conversation turn in LangGraph state.

#     This ensures the next message in the same thread can
#     access the previous question and answer.
#     """

#     rag_agent.update_state(
#         config,
#         {
#             "messages": [
#                 {
#                     "role": "user",
#                     "content": question,
#                 },
#                 {
#                     "role": "assistant",
#                     "content": answer,
#                 },
#             ],
#             "current_query": question,
#             "final_answer": answer,
#             "status": "Served from semantic cache.",
#             "plan": [
#                 "Semantic Cache HIT",
#                 "Retrieval: Skipped",
#             ],
#             "documents": [],
#         },
#     )


# # --------------------------------------------------
# # API routes
# # --------------------------------------------------

# @app.get("/")
# def home():
#     return {
#         "message": "Enterprise RAG API is live.",
#         "service": "Enterprise RAG",
#         "version": "1.0.0",
#     }


# # --------------------------------------------------
# # Health check
# # --------------------------------------------------

# @app.get("/health")
# def health():

#     if not rails_initialized:
#         raise HTTPException(
#             status_code=503,
#             detail="Application initialization is incomplete.",
#         )

#     return {
#         "status": "healthy",
#         "service": "Enterprise RAG API",
#         "guardrails": "initialized",
#     }


# # --------------------------------------------------
# # LangGraph visualization
# # --------------------------------------------------

# @app.get("/graph")
# def get_graph_image():

#     try:
#         png_bytes = rag_agent.get_graph().draw_mermaid_png()

#         return Response(
#             content=png_bytes,
#             media_type="image/png",
#         )

#     except Exception:
#         logger.exception("Could not generate graph image.")

#         raise HTTPException(
#             status_code=500,
#             detail="Could not generate graph image.",
#         )


# # --------------------------------------------------
# # Main RAG query endpoint
# # --------------------------------------------------

# @app.post("/query")
# def query(request: QueryRequest):

#     q = request.q.strip()
#     thread_id = request.thread_id.strip()

#     if not q:
#         raise HTTPException(
#             status_code=400,
#             detail="Please provide a valid question.",
#         )

#     if not thread_id:
#         raise HTTPException(
#             status_code=400,
#             detail="A valid thread_id is required.",
#         )

#     if not rails_initialized:
#         raise HTTPException(
#             status_code=503,
#             detail="Application initialization is incomplete.",
#         )

#     logger.info(
#         "Received query | thread=%s",
#         thread_id,
#     )

#     # --------------------------------------------------
#     # 1. LangGraph checkpoint configuration
#     # --------------------------------------------------

#     config = {
#         "configurable": {
#             "thread_id": thread_id,
#         }
#     }

#     # --------------------------------------------------
#     # 2. NeMo Guardrails
#     # --------------------------------------------------

#     try:
#         rail_fired, rail_response = guard(q)

#         if rail_fired:
#             logger.warning(
#                 "Guardrails blocked request | thread=%s",
#                 thread_id,
#             )

#             return {
#                 "question": q,
#                 "answer": rail_response,
#                 "thought_process": [
#                     "Intent: Guardrails Fired",
#                     "Retrieval: Skipped",
#                 ],
#                 "status": "Blocked by guardrails.",
#                 "sources": [],
#             }

#     except Exception:
#         logger.exception("Guardrails execution failed.")

#         raise HTTPException(
#             status_code=500,
#             detail="Unable to process the request through guardrails.",
#         )

#     # --------------------------------------------------
#     # 3. Semantic cache
#     # --------------------------------------------------

#     use_cache = bool(settings.USE_SEMANTIC_CACHE)

#     cache_allowed = (
#         use_cache
#         and not has_previous_messages(config)
#     )

#     # Use the question itself as the semantic cache query.
#     # Namespace separates this application's cache entries.
#     cache_query = q

#     if cache_allowed:

#         cached_answer = get_cached_answer(
#             cache_query,
#             namespace=CACHE_NAMESPACE,
#         )

#         if cached_answer and str(cached_answer).strip():

#             try:
#                 # Preserve conversation history even on a cache hit.
#                 record_cached_turn(
#                     config=config,
#                     question=q,
#                     answer=str(cached_answer),
#                 )

#             except Exception:
#                 logger.exception(
#                     "Could not record cached conversation turn. "
#                     "Continuing with the RAG pipeline."
#                 )

#             else:
#                 logger.info(
#                     "Semantic cache HIT | thread=%s",
#                     thread_id,
#                 )

#                 return {
#                     "question": q,
#                     "answer": cached_answer,
#                     "thought_process": [
#                         "Semantic Cache HIT",
#                         "Retrieval: Skipped",
#                     ],
#                     "status": "Served from cache.",
#                     "sources": [],
#                 }

#     # --------------------------------------------------
#     # 4. Initial agent state
#     # --------------------------------------------------

#     initial_state = {
#         "messages": [
#             {
#                 "role": "user",
#                 "content": q,
#             }
#         ],
#         "current_query": q,
#         "documents": [],
#         "plan": ["Start"],
#         "status": "Initializing Graph...",
#     }

#     # --------------------------------------------------
#     # 5. Execute LangGraph
#     # --------------------------------------------------

#     try:
#         logger.info(
#             "Starting LangGraph pipeline | thread=%s",
#             thread_id,
#         )

#         final_output = rag_agent.invoke(
#             initial_state,
#             config=config,
#         )

#         answer = final_output.get("final_answer", "")

#         if not answer or not str(answer).strip():
#             raise RuntimeError(
#                 "LangGraph returned an empty final answer."
#             )

#         # --------------------------------------------------
#         # 6. Save answer in semantic cache
#         # --------------------------------------------------

#         if cache_allowed:
#             save_cached_answer(
#                 cache_query=cache_query,
#                 answer=str(answer),
#                 namespace=CACHE_NAMESPACE,
#             )

#         # --------------------------------------------------
#         # 7. Final response
#         # --------------------------------------------------

#         logger.info(
#             "RAG pipeline completed successfully | thread=%s",
#             thread_id,
#         )

#         return {
#             "question": q,
#             "answer": answer,
#             "thought_process": final_output.get("plan", []),
#             "status": final_output.get("status", "Completed"),
#             "sources": final_output.get("documents", []),
#         }

#     except Exception:
#         logger.exception(
#             "Backend execution failed | thread=%s",
#             thread_id,
#         )

#         raise HTTPException(
#             status_code=500,
#             detail=(
#                 "An internal error occurred while processing "
#                 "your request. Please try again."
#             ),
#         )








import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.agents.graph import rag_agent
from app.config import settings
from app.guardrails import initialize_rails, guard


# --------------------------------------------------
# Logging and application state
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

rails_initialized = False

CACHE_NAMESPACE = "enterprise_rag"


# --------------------------------------------------
# Application lifecycle
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    global rails_initialized

    logger.info("Initializing Enterprise RAG API...")

    try:
        initialize_rails()
        rails_initialized = True
        logger.info("NeMo Guardrails initialized successfully.")

    except Exception:
        logger.exception("NeMo Guardrails initialization failed.")
        raise

    yield

    rails_initialized = False
    logger.info("Enterprise RAG API shutting down.")


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(
    title="Enterprise RAG API",
    description="LangGraph-based Enterprise RAG API with NeMo Guardrails.",
    version="1.0.0",
    lifespan=lifespan,
)


# --------------------------------------------------
# Request schema
# --------------------------------------------------

class QueryRequest(BaseModel):
    q: str = Field(
        ...,
        min_length=1,
        description="User question",
    )

    thread_id: str = Field(
        ...,
        min_length=1,
        description="Unique conversation identifier",
    )

    bypass_cache: bool = Field(
        default=False,
        description="Skip semantic cache lookup and storage for evaluation.",
    )


# --------------------------------------------------
# Semantic cache helpers
# --------------------------------------------------

def get_cached_answer(cache_query: str, namespace: str):
    """Retrieve a semantically similar answer from Redis."""

    try:
        from app.services.gcp.redis_semantic_cache import check_cache

        return check_cache(
            cache_query,
            namespace=namespace,
        )

    except Exception:
        logger.exception("Semantic cache lookup failed.")
        return None


def save_cached_answer(
    cache_query: str,
    answer: str,
    namespace: str,
):
    """Save a query and its answer in Redis."""

    try:
        from app.services.gcp.redis_semantic_cache import set_cache

        set_cache(
            cache_query,
            answer,
            namespace=namespace,
        )

    except Exception:
        logger.exception("Failed to save answer in semantic cache.")


# --------------------------------------------------
# Conversation history check
# --------------------------------------------------

def has_previous_messages(config: dict) -> bool:
    """Check whether the conversation already contains messages."""

    try:
        snapshot = rag_agent.get_state(config)

        if not snapshot or not snapshot.values:
            return False

        messages = snapshot.values.get("messages", [])

        return bool(messages)

    except Exception:
        logger.exception(
            "Could not inspect conversation history. "
            "Skipping semantic cache for safety."
        )
        return True


# --------------------------------------------------
# Record cached conversation turn
# --------------------------------------------------

def record_cached_turn(
    config: dict,
    question: str,
    answer: str,
):
    """Store a cache-served conversation turn in LangGraph state."""

    rag_agent.update_state(
        config,
        {
            "messages": [
                {
                    "role": "user",
                    "content": question,
                },
                {
                    "role": "assistant",
                    "content": answer,
                },
            ],
            "current_query": question,
            "final_answer": answer,
            "status": "Served from semantic cache.",
            "plan": [
                "Semantic Cache HIT",
                "Retrieval: Skipped",
            ],
            "documents": [],
        },
    )


# --------------------------------------------------
# API routes
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Enterprise RAG API is live.",
        "service": "Enterprise RAG",
        "version": "1.0.0",
    }


@app.get("/health")
def health():

    if not rails_initialized:
        raise HTTPException(
            status_code=503,
            detail="Application initialization is incomplete.",
        )

    return {
        "status": "healthy",
        "service": "Enterprise RAG",
        "guardrails": "initialized",
    }


@app.get("/graph")
def get_graph_image():

    try:
        png_bytes = rag_agent.get_graph().draw_mermaid_png()

        return Response(
            content=png_bytes,
            media_type="image/png",
        )

    except Exception:
        logger.exception("Could not generate graph image.")

        raise HTTPException(
            status_code=500,
            detail="Could not generate graph image.",
        )


# --------------------------------------------------
# Main RAG query endpoint
# --------------------------------------------------

@app.post("/query")
def query(request: QueryRequest):

    q = request.q.strip()
    thread_id = request.thread_id.strip()

    if not q:
        raise HTTPException(
            status_code=400,
            detail="Please provide a valid question.",
        )

    if not thread_id:
        raise HTTPException(
            status_code=400,
            detail="A valid thread_id is required.",
        )

    if not rails_initialized:
        raise HTTPException(
            status_code=503,
            detail="Application initialization is incomplete.",
        )

    logger.info(
        "Received query | thread=%s | bypass_cache=%s",
        thread_id,
        request.bypass_cache,
    )

    # --------------------------------------------------
    # 1. LangGraph checkpoint configuration
    # --------------------------------------------------

    config = {
        "configurable": {
            "thread_id": thread_id,
        }
    }

    # --------------------------------------------------
    # 2. NeMo Guardrails
    # --------------------------------------------------

    try:
        rail_fired, rail_response = guard(q)

        if rail_fired:
            logger.warning(
                "Guardrails blocked request | thread=%s",
                thread_id,
            )

            return {
                "question": q,
                "answer": rail_response,
                "thought_process": [
                    "Intent: Guardrails Fired",
                    "Retrieval: Skipped",
                ],
                "status": "Blocked by guardrails.",
                "sources": [],
            }

    except Exception:
        logger.exception("Guardrails execution failed.")

        raise HTTPException(
            status_code=500,
            detail="Unable to process the request through guardrails.",
        )

    # --------------------------------------------------
    # 3. Semantic cache
    # --------------------------------------------------

    use_cache = bool(settings.USE_SEMANTIC_CACHE)

    cache_allowed = (
        use_cache
        and not request.bypass_cache
        and not has_previous_messages(config)
    )

    cache_query = q

    if request.bypass_cache:
        logger.info(
            "Semantic cache bypassed for evaluation | thread=%s",
            thread_id,
        )

    if cache_allowed:

        cached_answer = get_cached_answer(
            cache_query,
            namespace=CACHE_NAMESPACE,
        )

        if cached_answer and str(cached_answer).strip():

            try:
                record_cached_turn(
                    config=config,
                    question=q,
                    answer=str(cached_answer),
                )

            except Exception:
                logger.exception(
                    "Could not record cached conversation turn. "
                    "Continuing with the RAG pipeline."
                )

            else:
                logger.info(
                    "Semantic cache HIT | thread=%s",
                    thread_id,
                )

                return {
                    "question": q,
                    "answer": cached_answer,
                    "thought_process": [
                        "Semantic Cache HIT",
                        "Retrieval: Skipped",
                    ],
                    "status": "Served from cache.",
                    "sources": [],
                }

    # --------------------------------------------------
    # 4. Initial agent state
    # --------------------------------------------------

    initial_state = {
        "messages": [
            {
                "role": "user",
                "content": q,
            }
        ],
        "current_query": q,
        "documents": [],
        "plan": ["Start"],
        "status": "Initializing Graph...",
    }

    # --------------------------------------------------
    # 5. Execute LangGraph
    # --------------------------------------------------

    try:
        logger.info(
            "Starting LangGraph pipeline | thread=%s",
            thread_id,
        )

        final_output = rag_agent.invoke(
            initial_state,
            config=config,
        )

        answer = final_output.get("final_answer", "")

        if not answer or not str(answer).strip():
            raise RuntimeError(
                "LangGraph returned an empty final answer."
            )

        # --------------------------------------------------
        # 6. Save answer in semantic cache
        # --------------------------------------------------

        if cache_allowed:
            save_cached_answer(
                cache_query=cache_query,
                answer=str(answer),
                namespace=CACHE_NAMESPACE,
            )

        # --------------------------------------------------
        # 7. Final response
        # --------------------------------------------------

        logger.info(
            "RAG pipeline completed successfully | thread=%s",
            thread_id,
        )

        return {
            "question": q,
            "answer": answer,
            "thought_process": final_output.get("plan", []),
            "status": final_output.get("status", "Completed"),
            "sources": final_output.get("documents", []),
        }

    except Exception:
        logger.exception(
            "Backend execution failed | thread=%s",
            thread_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "An internal error occurred while processing "
                "your request. Please try again."
            ),
        )
