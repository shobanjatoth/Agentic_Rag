

import logging
import os

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from app.agents.state import AgentState
from app.agents.nodes.planner import planner_node
from app.agents.nodes.retriever import retrieve_node
from app.agents.nodes.responder import generate_node


logger = logging.getLogger(__name__)


# --------------------------------------------------
# 1. Graph definition
# --------------------------------------------------

workflow = StateGraph(AgentState)

workflow.add_node("planner", planner_node)
workflow.add_node("retriever", retrieve_node)
workflow.add_node("responder", generate_node)


# --------------------------------------------------
# 2. Conditional routing
# --------------------------------------------------

def route_planner(state: AgentState):
    """
    Conversational queries:
        Planner -> Responder

    Technical queries:
        Planner -> Retriever -> Responder
    """

    current_query = state.get("current_query", "")

    if current_query == "CONVERSATIONAL":
        logger.info("Routing to responder.")
        return "responder"

    logger.info("Routing to retriever.")
    return "retriever"


workflow.set_entry_point("planner")

workflow.add_conditional_edges(
    "planner",
    route_planner,
    {
        "retriever": "retriever",
        "responder": "responder",
    },
)

workflow.add_edge("retriever", "responder")
workflow.add_edge("responder", END)


# --------------------------------------------------
# 3. Checkpointer configuration
# --------------------------------------------------

def _build_checkpointer():
    """
    LOCAL_MODE=true:
        Uses MemorySaver for local development.

    LOCAL_MODE=false:
        Uses Neon PostgreSQL with a connection pool.
    """

    local_mode = (
        os.getenv("LOCAL_MODE", "true").lower() == "true"
    )

    if local_mode:

        logger.info(
            "Using MemorySaver for local development."
        )

        return MemorySaver()

    try:

        from psycopg_pool import ConnectionPool
        from langgraph.checkpoint.postgres import PostgresSaver
        from app.config import settings

        database_url = settings.DATABASE_URL

        if not database_url:
            raise ValueError(
                "DATABASE_URL is not configured."
            )

        # Create PostgreSQL connection pool.
        pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=5,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
            },
            open=True,
        )

        pool.wait()

        # Initialize LangGraph PostgreSQL checkpointer.
        checkpointer = PostgresSaver(pool)

        checkpointer.setup()

        logger.info(
            "Neon PostgreSQL checkpointer initialized."
        )

        return checkpointer

    except Exception:

        logger.exception(
            "Failed to initialize PostgreSQL checkpointer."
        )

        # Do not silently lose persistent conversation memory.
        raise


# --------------------------------------------------
# 4. Compile LangGraph
# --------------------------------------------------

checkpointer = _build_checkpointer()

rag_agent = workflow.compile(
    checkpointer=checkpointer
)

logger.info("Enterprise Agentic RAG graph compiled successfully.")
