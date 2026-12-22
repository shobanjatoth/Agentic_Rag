
# import logging

# from app.agents.state import AgentState
# from app.gateway import get_langchain_llm


# logger = logging.getLogger(__name__)


# # Portkey-backed LLM
# # Handles provider routing, fallback, caching and retries.
# llm = get_langchain_llm(feature="planner")


# def planner_node(state: AgentState):
#     """
#     Planner determines whether a search is needed
#     based on the entire conversation history.
#     """

#     # ------------------------------------------
#     # 1. Build conversation history
#     # ------------------------------------------

#     history = ""

#     for msg in state["messages"][:-1]:
#         role = "User" if msg["role"] == "user" else "Assistant"
#         history += f"{role}: {msg['content']}\n"

#     # Get latest user message
#     user_message = (
#         state["messages"][-1]["content"]
#         if state["messages"]
#         else ""
#     )

#     # ------------------------------------------
#     # 2. Build planner prompt
#     # ------------------------------------------

#     prompt = f"""
# You are an intelligent Assistant Planner.

# Analyze the conversation history and the latest user message.

# CONVERSATION HISTORY:
# {history}

# LATEST MESSAGE:
# "{user_message}"

# TASK:

# 1. If the latest message is a greeting (hi, hello)
#    or a question that can be answered using ONLY
#    the conversation history above, respond with:
#    CONVERSATIONAL

# 2. If it is a technical question about Kubernetes,
#    Intel, or Networking that requires fresh
#    documentation, output a refined search query.

# OUTPUT RULES:
# - Output ONLY "CONVERSATIONAL" or the refined search query.
# - Do not provide explanations.
# - Do not include additional text.
# """

#     # ------------------------------------------
#     # 3. Get planner decision
#     # ------------------------------------------

#     try:
#         logger.info("Planner is analyzing the conversation.")

#         response = llm.invoke(prompt)

#         decision = response.content.strip()

#         logger.info(
#             "Planner decision: %s",
#             decision,
#         )

#     except Exception:
#         logger.exception("Planner LLM execution failed.")
#         raise

#     # ------------------------------------------
#     # 4. Handle conversational queries
#     # ------------------------------------------

#     if decision.upper() == "CONVERSATIONAL":

#         return {
#             "current_query": "CONVERSATIONAL",
#             "status": "Handling conversationally (using memory)...",
#             "plan": [
#                 "Intent: Conversational/Memory",
#                 "Retrieval: Skipped",
#             ],
#         }

#     # ------------------------------------------
#     # 5. Handle technical research queries
#     # ------------------------------------------

#     return {
#         "current_query": decision,
#         "status": (
#             f"Technical research needed. "
#             f"Searching for: {decision}"
#         ),
#         "plan": [
#             "Intent: Technical",
#             f"Search Term: {decision}",
#         ],
#     }










import logging
import re

from app.agents.state import AgentState
from app.gateway import get_langchain_llm


logger = logging.getLogger(__name__)

llm = get_langchain_llm(feature="planner")


# Technical topics supported by this IT Copilot.
# Include common abbreviations and spelling variations.
TECHNICAL_TOPIC_PATTERNS = [
    r"\bkubernetes\b",
    r"\bkubernaties\b",
    r"\bkubernates\b",
    r"\bk8s\b",
    r"\bintel\b",
    r"\bbgp\b",
    r"\bvlan\b",
    r"\bsdn\b",
    r"\bsr[\s-]?iov\b",
    r"\bfpga\b",
    r"\bnic\b",
    r"\bnetwork(?:ing)?\b",
    r"\brouting\b",
    r"\bswitching\b",
    r"\bcontainer(?:s)?\b",
    r"\bdocker\b",
    r"\bkubelet\b",
    r"\bkube[\s-]?proxy\b",
    r"\bkube[\s-]?scheduler\b",
    r"\bpod(?:s)?\b",
    r"\bcluster(?:s)?\b",
]


def contains_technical_topic(message: str) -> bool:
    """Check whether a message contains a supported technical topic."""

    message = message.lower()

    return any(
        re.search(pattern, message)
        for pattern in TECHNICAL_TOPIC_PATTERNS
    )


def planner_node(state: AgentState):
    """
    Determine whether the latest message needs technical retrieval
    or can be handled conversationally.
    """

    messages = state.get("messages", [])

    if not messages:
        return {
            "current_query": "CONVERSATIONAL",
            "status": "No user message provided.",
            "plan": [
                "Intent: Conversational",
                "Retrieval: Skipped",
            ],
        }

    # ------------------------------------------
    # 1. Build conversation history
    # ------------------------------------------

    history = ""

    for msg in messages[:-1]:
        role = "User" if msg.get("role") == "user" else "Assistant"
        history += f"{role}: {msg.get('content', '')}\n"

    user_message = str(
        messages[-1].get("content", "")
    ).strip()

    if not user_message:
        return {
            "current_query": "CONVERSATIONAL",
            "status": "Empty user message.",
            "plan": [
                "Intent: Conversational",
                "Retrieval: Skipped",
            ],
        }

    # ------------------------------------------
    # 2. Identify direct technical questions
    # ------------------------------------------

    direct_technical_question = contains_technical_topic(
        user_message
    )

    # ------------------------------------------
    # 3. Build planner prompt
    # ------------------------------------------

    prompt = f"""
You are the planning component of an Enterprise IT Copilot.

Analyze the conversation history and the latest user message.

CONVERSATION HISTORY:
{history}

LATEST USER MESSAGE:
{user_message}

YOUR TASK:

Choose one of these two actions:

1. CONVERSATIONAL
Use this ONLY for:
- Greetings and casual conversation.
- Questions that can be answered using the existing conversation history.
- Follow-up questions that clearly refer to an earlier answer and
  do not require additional technical knowledge.

2. TECHNICAL RETRIEVAL
Use this for questions that require technical knowledge or documentation
about:
- Kubernetes and container orchestration.
- Intel hardware and technologies.
- Enterprise networking, BGP, VLAN, SDN and routing.
- Related infrastructure and IT technologies.

IMPORTANT RULES:
- Technical knowledge questions MUST use retrieval.
- Do not answer technical questions from your own general knowledge.
- Do not classify a technical question as conversational simply because
  you already know its answer.
- Correct obvious spelling mistakes in technical search queries.
- For follow-up questions, use the conversation history to understand
  the technical topic.

OUTPUT FORMAT:
For conversational messages, output exactly:
CONVERSATIONAL

For technical questions, output only a refined search query.

Do not provide an answer or explanation.
"""

    # ------------------------------------------
    # 4. Get planner decision
    # ------------------------------------------

    try:
        logger.info("Planner is analyzing the conversation.")

        response = llm.invoke(prompt)

        decision = str(response.content).strip()

        logger.info("Planner decision: %s", decision)

    except Exception:
        logger.exception("Planner LLM execution failed.")
        raise

    # ------------------------------------------
    # 5. Handle conversational queries
    # ------------------------------------------

    # Deterministic override:
    # A direct question mentioning a supported technical topic
    # must not be skipped by the LLM planner.

    if decision.upper() == "CONVERSATIONAL":

        if direct_technical_question:
            logger.warning(
                "Planner returned CONVERSATIONAL for a technical "
                "question. Overriding decision to retrieval."
            )

            decision = user_message

        else:
            return {
                "current_query": "CONVERSATIONAL",
                "status": "Handling conversationally using memory.",
                "plan": [
                    "Intent: Conversational/Memory",
                    "Retrieval: Skipped",
                ],
            }

    # ------------------------------------------
    # 6. Clean technical search query
    # ------------------------------------------

    decision = re.sub(
        r"^(technical retrieval|search query|retrieval)\s*:\s*",
        "",
        decision,
        flags=re.IGNORECASE,
    ).strip().strip('"').strip("'")

    # Fallback if planner returns an empty response.
    if not decision:
        decision = user_message

    # ------------------------------------------
    # 7. Return technical retrieval decision
    # ------------------------------------------

    logger.info("Technical retrieval query: %s", decision)

    return {
        "current_query": decision,
        "status": f"Technical research needed. Searching for: {decision}",
        "plan": [
            "Intent: Technical",
            f"Search Term: {decision}",
        ],
    }
