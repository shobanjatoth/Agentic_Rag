# import os
# import logfire
# from langgraph.graph import StateGraph, END
# from langgraph.checkpoint.memory import MemorySaver
# from app.agents.state import AgentState
# from app.agents.nodes.planner import planner_node
# from app.agents.nodes.retriever import retrieve_node
# from app.agents.nodes.responder import generate_node


# # --- Graph definition ---
# workflow = StateGraph(AgentState)
# workflow.add_node("planner", planner_node)
# workflow.add_node("retriever", retrieve_node)
# workflow.add_node("responder", generate_node)


# def route_planner(state: AgentState):
#     if state["current_query"] == "CONVERSATIONAL":
#         return "responder"
#     return "retriever"


# workflow.set_entry_point("planner")
# workflow.add_conditional_edges(
#     "planner",
#     route_planner,
#     {"retriever": "retriever", "responder": "responder"},
# )
# workflow.add_edge("retriever", "responder")
# workflow.add_edge("responder", END)


# # --- Checkpointer: Postgres in cloud, MemorySaver locally ---
# def _build_checkpointer():
#     """
#     LOCAL_MODE=true  → MemorySaver (default, no DB needed)
#     LOCAL_MODE=false → PostgresSaver backed by Cloud SQL
#                        Falls back to MemorySaver if connection fails.
#     """
#     local_mode = os.getenv("LOCAL_MODE", "true").lower() == "true"

#     if local_mode:
#         logfire.info("🧠 Checkpointer: MemorySaver (LOCAL_MODE=true)")
#         return MemorySaver()

#     try:
#         from langgraph.checkpoint.postgres import PostgresSaver
#         from app.services.gcp.database_service import get_db_pool

#         pool = get_db_pool()
#         if pool is None:
#             logfire.warning("⚠️ Postgres pool unavailable — falling back to MemorySaver")
#             return MemorySaver()

#         checkpointer = PostgresSaver(pool)
#         checkpointer.setup()  # creates checkpoint tables on first run
#         logfire.info("✅ Checkpointer: PostgresSaver (persistent memory)")
#         return checkpointer

#     except Exception as e:
#         logfire.error(f"❌ PostgresSaver init failed, using MemorySaver: {e}")
#         return MemorySaver()


# checkpointer = _build_checkpointer()
# rag_agent = workflow.compile(checkpointer=checkpointer)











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
    Routes conversational queries directly to the responder.
    Technical queries go through retrieval first.
    """

    if state["current_query"] == "CONVERSATIONAL":
        return "responder"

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
        Uses MemorySaver (temporary in-memory checkpoints).

    LOCAL_MODE=false:
        Uses Neon PostgreSQL through PostgresSaver.
        Falls back to MemorySaver if PostgreSQL fails.
    """

    local_mode = (
        os.getenv("LOCAL_MODE", "true").lower() == "true"
    )

    if local_mode:
        logger.info(
            "Checkpointer initialized: MemorySaver."
        )
        return MemorySaver()

    try:
        from psycopg import Connection
        from langgraph.checkpoint.postgres import PostgresSaver
        from app.config import settings

        database_url = settings.DATABASE_URL

        if not database_url:
            raise ValueError(
                "DATABASE_URL is not configured."
            )

        connection = Connection.connect(
            database_url,
            autocommit=True,
            prepare_threshold=0,
        )

        checkpointer = PostgresSaver(connection)

        checkpointer.setup()

        logger.info(
            "Checkpointer initialized: Neon PostgreSQL."
        )

        # Keep the connection alive for the application's lifetime.
        checkpointer._connection = connection

        return checkpointer

    except Exception:
        logger.exception(
            "PostgreSQL checkpointer initialization failed. "
            "Falling back to MemorySaver."
        )

        return MemorySaver()


# --------------------------------------------------
# 4. Compile LangGraph
# --------------------------------------------------

checkpointer = _build_checkpointer()

rag_agent = workflow.compile(
    checkpointer=checkpointer
)

