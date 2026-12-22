# from typing import TypedDict, List, Annotated
# import operator


# class AgentState(TypedDict):
#     # Using Annotated with operator.add ensures that messages 
#     # are appended to the history rather than replaced.
#     messages: Annotated[List[dict], operator.add]
#     current_query: str
#     documents: List[str]
#     plan: List[str]
#     status: str
#     final_answer: str




import operator
from typing import Annotated, List, TypedDict


class AgentState(TypedDict, total=False):
    """
    Shared state for the Enterprise Agentic RAG workflow.

    Planner:
        Updates current_query and plan.

    Retriever:
        Updates documents and status.

    Responder:
        Updates final_answer, status, plan and messages.
    """

    # Conversation history.
    # New messages are appended instead of replacing existing ones.
    messages: Annotated[List[dict], operator.add]

    # Planner output: technical search query or CONVERSATIONAL.
    current_query: str

    # Retrieved documentation from Qdrant and FlashRank.
    documents: List[str]

    # Execution steps and reasoning summary.
    plan: List[str]

    # Current workflow status.
    status: str

    # Final generated response.
    final_answer: str
