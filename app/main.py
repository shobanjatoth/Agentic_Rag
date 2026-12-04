# # ============================================================
# # CRITICAL: logfire MUST be configured before ALL other imports
# # so that spans from all modules are captured from the start.
# # ============================================================
# import logfire
# import os
# from dotenv import load_dotenv

# load_dotenv()
# logfire.configure(token=os.getenv("LOGFIRE_TOKEN"))

# # Now safe to import app modules
# from fastapi import FastAPI, Response
# from app.agents.graph import rag_agent
# from app.guardrails import initialize_rails, guard

# from pydantic import BaseModel
# from typing import Optional


# app = FastAPI(title="Enterprise Agentic RAG API")


# @app.on_event("startup")
# def startup_event():
#     initialize_rails()


# class QueryRequest(BaseModel):
#     q: str
#     thread_id: Optional[str] = "default_user"


# @app.get("/")
# def home():
#     return {"message": "Enterprise LangGraph RAG API is live."}


# @app.get("/graph")
# def get_graph_image():
#     try:
#         png_bytes = rag_agent.get_graph().draw_mermaid_png()
#         return Response(content=png_bytes, media_type="image/png")
#     except Exception as e:
#         return {"error": f"Could not generate graph image: {e}"}


# @app.post("/query")
# def query(request: QueryRequest):
#     q = request.q
#     thread_id = request.thread_id

#     initial_state = {
#         "messages": [{"role": "user", "content": q}],
#         "current_query": q,
#         "documents": [],
#         "plan": ["Start"],
#         "status": "Initializing Graph...",
#     }
#     config = {"configurable": {"thread_id": thread_id}}

#     try:
#         # Gate 1: NeMo Guardrails — blocks off-topic / jailbreaks
#         rail_fired, rail_response = guard(q)
#         if rail_fired:
#             logfire.info(f"🛡️ Request blocked by guardrails | thread={thread_id}")
#             return {
#                 "question": q,
#                 "answer": rail_response,
#                 "thought_process": ["Intent: Guardrails Fired", "Retrieval: Skipped"],
#                 "status": "Blocked by guardrails.",
#                 "sources": [],
#             }

#         # Gate 2: Semantic Cache — serve instantly if a similar query was answered before
#         if os.getenv("USE_SEMANTIC_CACHE", "false").lower() == "true":
#             try:
#                 from app.services.gcp.redis_semantic_cache import check_cache
#                 cached = check_cache(q)
#                 if cached:
#                     logfire.info(f"⚡ Semantic cache HIT | thread={thread_id}")
#                     return {
#                         "question": q,
#                         "answer": cached,
#                         "thought_process": ["⚡ Semantic Cache HIT — instant response"],
#                         "status": "Served from cache.",
#                         "sources": [],
#                     }
#             except Exception as e:
#                 logfire.warning(f"⚠️ Cache check failed (non-fatal): {e}")

#         # Gate 3: LangGraph RAG pipeline
#         final_output = rag_agent.invoke(initial_state, config=config)

#         answer = final_output.get("final_answer", "")

#         # Store successful answer in semantic cache for future hits
#         if os.getenv("USE_SEMANTIC_CACHE", "false").lower() == "true" and answer:
#             try:
#                 from app.services.gcp.redis_semantic_cache import set_cache
#                 set_cache(q, answer)
#             except Exception:
#                 pass

#         return {
#             "question": q,
#             "answer": answer,
#             "thought_process": final_output.get("plan"),
#             "status": final_output.get("status"),
#             "sources": final_output.get("documents", []),
#         }

#     except Exception as e:
#         logfire.error(f"❌ Backend Execution Failed: {e}")
#         return {
#             "question": q,
#             "answer": "I apologize, but I encountered an internal error. Please try again.",
#             "thought_process": ["Error encountered during execution."],
#             "status": "error",
#             "sources": [],
#         }










import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Response
from pydantic import BaseModel

from app.agents.graph import rag_agent
from app.guardrails import initialize_rails, guard


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Application lifecycle
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing Enterprise RAG API...")

    try:
        initialize_rails()
        logger.info("NeMo Guardrails initialized successfully.")
    except Exception:
        logger.exception("Failed to initialize NeMo Guardrails.")
        raise

    yield

    logger.info("Enterprise RAG API shutting down.")


app = FastAPI(
    title="Enterprise RAG API",
    description="LangGraph-based RAG API with NeMo Guardrails.",
    version="1.0.0",
    lifespan=lifespan,
)


# --------------------------------------------------
# Request schema
# --------------------------------------------------

class QueryRequest(BaseModel):
    q: str
    thread_id: Optional[str] = "default_user"


# --------------------------------------------------
# Semantic cache helpers
# --------------------------------------------------

def get_cached_answer(query: str):
    """
    Retrieve an answer from Upstash Redis semantic cache.

    Cache failures are non-fatal. The RAG pipeline
    will continue if the cache is unavailable.
    """
    try:
        from app.services.gcp.redis_semantic_cache import check_cache

        return check_cache(query)

    except Exception:
        logger.exception("Semantic cache lookup failed.")
        return None


def save_cached_answer(query: str, answer: str):
    """
    Store a successful answer in the semantic cache.
    """
    try:
        from app.services.gcp.redis_semantic_cache import set_cache

        set_cache(query, answer)

    except Exception:
        logger.exception("Failed to save answer in semantic cache.")


# --------------------------------------------------
# API routes
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Enterprise RAG API is live."
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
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

        return {
            "error": "Could not generate graph image."
        }


@app.post("/query")
def query(request: QueryRequest):

    q = request.q.strip()
    thread_id = request.thread_id or "default_user"

    if not q:
        return {
            "question": q,
            "answer": "Please provide a valid question.",
            "thought_process": [],
            "status": "Invalid request.",
            "sources": [],
        }

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    initial_state = {
        "messages": [
            {
                "role": "user",
                "content": q
            }
        ],
        "current_query": q,
        "documents": [],
        "plan": ["Start"],
        "status": "Initializing Graph...",
    }

    try:

        # ------------------------------------------
        # Gate 1: NeMo Guardrails
        # ------------------------------------------

        rail_fired, rail_response = guard(q)

        if rail_fired:
            logger.warning(
                "Request blocked by guardrails | thread=%s",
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

        # ------------------------------------------
        # Gate 2: Semantic Cache
        # ------------------------------------------

        use_cache = (
            os.getenv("USE_SEMANTIC_CACHE", "false").lower() == "true"
        )

        if use_cache:
            cached_answer = get_cached_answer(q)

            if cached_answer:
                logger.info(
                    "Semantic cache HIT | thread=%s",
                    thread_id,
                )

                return {
                    "question": q,
                    "answer": cached_answer,
                    "thought_process": [
                        "Semantic Cache HIT - instant response"
                    ],
                    "status": "Served from cache.",
                    "sources": [],
                }

        # ------------------------------------------
        # Gate 3: LangGraph RAG pipeline
        # ------------------------------------------

        logger.info(
            "Starting RAG pipeline | thread=%s",
            thread_id,
        )

        final_output = rag_agent.invoke(
            initial_state,
            config=config,
        )

        answer = final_output.get("final_answer", "")

        # ------------------------------------------
        # Gate 4: Store answer in semantic cache
        # ------------------------------------------

        if use_cache and answer:
            save_cached_answer(q, answer)

        logger.info(
            "RAG pipeline completed | thread=%s",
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

        return {
            "question": q,
            "answer": (
                "I apologize, but I encountered an internal error. "
                "Please try again."
            ),
            "thought_process": [
                "Error encountered during execution."
            ],
            "status": "error",
            "sources": [],
        }
