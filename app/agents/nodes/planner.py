# from app.agents.state import AgentState
# from app.gateway import get_langchain_llm
# import logfire

# # Portkey-backed LLM: fallback + cache + retry — same .invoke() interface as ChatGroq
# llm = get_langchain_llm(feature="planner")

# def planner_node(state: AgentState):
#     """
#     The Planner determines if a search is needed based on the ENTIRE conversation.
#     """
#     # Get the conversation history (excluding the latest message)
#     history = ""
#     for msg in state["messages"][:-1]:
#         role = "User" if msg["role"] == "user" else "Assistant"
#         history += f"{role}: {msg['content']}\n"
    
#     user_message = state["messages"][-1]["content"] if state["messages"] else ""
    
#     prompt = f"""
#     You are an intelligent Assistant Planner. 
#     Analyze the conversation history and the latest user message.
    
#     CONVERSATION HISTORY:
#     {history}
    
#     LATEST MESSAGE:
#     "{user_message}"
    
#     Task:
#     1. If the latest message is a greeting (hi, hello) or a question that can be answered using ONLY the conversation history above (e.g., "what is my name"), respond with 'CONVERSATIONAL'.
#     2. If it is a technical question about Kubernetes, Intel, or Networking that requires fresh documentation, output a refined search query.
    
#     Output ONLY 'CONVERSATIONAL' or the search query.
#     """
    
#     with logfire.span("🧠 Planner Decision"):
#         decision = llm.invoke(prompt).content.strip()
#         logfire.info(f"Intent identified: {decision}")
    
#     if decision == "CONVERSATIONAL":
#         return {
#             "current_query": "CONVERSATIONAL",
#             "status": "Handling conversationally (using memory)...",
#             "plan": ["Intent: Conversational/Memory", "Retrieval: Skipped"]
#         }
    
#     return {
#         "current_query": decision,
#         "status": f"Technical research needed. Searching for: {decision}",
#         "plan": ["Intent: Technical", f"Search Term: {decision}"]
#     }











import logging

from app.agents.state import AgentState
from app.gateway import get_langchain_llm


logger = logging.getLogger(__name__)


# Portkey-backed LLM
# Handles provider routing, fallback, caching and retries.
llm = get_langchain_llm(feature="planner")


def planner_node(state: AgentState):
    """
    Planner determines whether a search is needed
    based on the entire conversation history.
    """

    # ------------------------------------------
    # 1. Build conversation history
    # ------------------------------------------

    history = ""

    for msg in state["messages"][:-1]:
        role = "User" if msg["role"] == "user" else "Assistant"
        history += f"{role}: {msg['content']}\n"

    # Get latest user message
    user_message = (
        state["messages"][-1]["content"]
        if state["messages"]
        else ""
    )

    # ------------------------------------------
    # 2. Build planner prompt
    # ------------------------------------------

    prompt = f"""
You are an intelligent Assistant Planner.

Analyze the conversation history and the latest user message.

CONVERSATION HISTORY:
{history}

LATEST MESSAGE:
"{user_message}"

TASK:

1. If the latest message is a greeting (hi, hello)
   or a question that can be answered using ONLY
   the conversation history above, respond with:
   CONVERSATIONAL

2. If it is a technical question about Kubernetes,
   Intel, or Networking that requires fresh
   documentation, output a refined search query.

OUTPUT RULES:
- Output ONLY "CONVERSATIONAL" or the refined search query.
- Do not provide explanations.
- Do not include additional text.
"""

    # ------------------------------------------
    # 3. Get planner decision
    # ------------------------------------------

    try:
        logger.info("Planner is analyzing the conversation.")

        response = llm.invoke(prompt)

        decision = response.content.strip()

        logger.info(
            "Planner decision: %s",
            decision,
        )

    except Exception:
        logger.exception("Planner LLM execution failed.")
        raise

    # ------------------------------------------
    # 4. Handle conversational queries
    # ------------------------------------------

    if decision.upper() == "CONVERSATIONAL":

        return {
            "current_query": "CONVERSATIONAL",
            "status": "Handling conversationally (using memory)...",
            "plan": [
                "Intent: Conversational/Memory",
                "Retrieval: Skipped",
            ],
        }

    # ------------------------------------------
    # 5. Handle technical research queries
    # ------------------------------------------

    return {
        "current_query": decision,
        "status": (
            f"Technical research needed. "
            f"Searching for: {decision}"
        ),
        "plan": [
            "Intent: Technical",
            f"Search Term: {decision}",
        ],
    }
