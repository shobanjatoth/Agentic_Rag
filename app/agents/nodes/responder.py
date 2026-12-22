
import logging

from app.agents.state import AgentState
from app.gateway import get_langchain_llm


logger = logging.getLogger(__name__)


def generate_node(state: AgentState):
    """
    Generates the final response using:
    - Conversation history for conversational queries.
    - Retrieved documentation for technical RAG queries.
    - Groq as the primary LLM with Gemini fallback.
    """

    query = state.get("current_query", "")
    messages = state.get("messages", [])

    # ------------------------------------------
    # 1. Get latest user message
    # ------------------------------------------

    user_msg = ""

    if messages:
        user_msg = messages[-1].get("content", "")

    # ------------------------------------------
    # 2. Build conversation history
    # ------------------------------------------

    history = []

    for msg in messages[:-1]:

        role = msg.get("role", "user").capitalize()
        content = msg.get("content", "")

        history.append(f"{role}: {content}")

    history_str = "\n".join(history)

    # ------------------------------------------
    # 3. Conversational response
    # ------------------------------------------

    if query == "CONVERSATIONAL":

        logger.info(
            "Generating conversational response using memory."
        )

        prompt = f"""
You are a friendly and helpful Enterprise AI Assistant.

Respond naturally to the user's latest message.

Use the conversation history when relevant.
Do not unnecessarily repeat previous information.

CONVERSATION HISTORY:
{history_str}

LATEST MESSAGE:
{user_msg}
"""

    # ------------------------------------------
    # 4. Technical RAG response
    # ------------------------------------------

    else:

        logger.info(
            "Generating technical RAG response."
        )

        documents = state.get("documents", [])

        # Prevent unsupported answers when retrieval is empty.
        if not documents:

            logger.warning(
                "No relevant documentation was retrieved."
            )

            content = (
                "I couldn't find relevant information in the "
                "available enterprise documentation to answer "
                "your question accurately. Please try rephrasing "
                "your question or provide a relevant document."
            )

            return {
                "final_answer": content,
                "status": "No relevant documentation retrieved.",
                "plan": list(state.get("plan", [])),
                "messages": [
                    {
                        "role": "assistant",
                        "content": content,
                    }
                ],
            }

        # Build retrieved context.
        max_context_chars = 25000
        context_parts = []
        current_length = 0

        for doc in documents:

            if isinstance(doc, str):
                doc_text = doc

            elif isinstance(doc, dict):
                doc_text = doc.get(
                    "content",
                    str(doc)
                )

            else:
                doc_text = str(doc)

            if not doc_text:
                continue

            remaining = max_context_chars - current_length

            if len(doc_text) > remaining:
                logger.warning(
                    "Context truncated to configured limit."
                )

                if remaining > 0:
                    context_parts.append(
                        doc_text[:remaining]
                    )

                break

            context_parts.append(doc_text)
            current_length += len(doc_text)

        full_context = "\n\n".join(context_parts)

        if not full_context.strip():

            content = (
                "The retrieved documents did not contain "
                "usable information for your question."
            )

            return {
                "final_answer": content,
                "status": "Retrieved context was empty.",
                "plan": list(state.get("plan", [])),
                "messages": [
                    {
                        "role": "assistant",
                        "content": content,
                    }
                ],
            }

        prompt = f"""
You are a Senior Technical Architect specializing in
Kubernetes, Intel hardware, and enterprise networking.

Answer the user's question using the retrieved technical
documentation as your primary and authoritative source.

IMPORTANT RULES:

1. Base technical claims on the provided documentation.
2. Do not invent commands, configurations, specifications,
   or technical details.
3. If the documentation does not contain enough information,
   clearly explain what information is missing.
4. Use conversation history only to understand context
   and follow-up questions.
5. Explain technical concepts clearly and step by step
   when appropriate.
6. Do not claim that a source contains information that
   is not actually present in the retrieved context.

RETRIEVED TECHNICAL DOCUMENTATION:

{full_context}

CONVERSATION HISTORY:

{history_str}

USER QUESTION:

{user_msg}

Provide a clear and accurate answer.
"""

    # ------------------------------------------
    # 5. Generate response through LLM gateway
    # ------------------------------------------

    try:

        logger.info(
            "Sending generation request through LLM gateway."
        )

        llm = get_langchain_llm(
            feature="responder"
        )

        response = llm.invoke(prompt)

        content = response.content

        if isinstance(content, list):
            content = "\n".join(
                str(item) for item in content
            )

        if not content or not str(content).strip():
            raise ValueError(
                "LLM returned an empty response."
            )

        content = str(content).strip()

        # --------------------------------------
        # 6. Update agent state
        # --------------------------------------

        current_plan = list(
            state.get("plan", [])
        )

        logger.info(
            "Response successfully generated."
        )

        return {
            "final_answer": content,
            "status": "Response generated.",
            "plan": current_plan,
            "messages": [
                {
                    "role": "assistant",
                    "content": content,
                }
            ],
        }

    except Exception:

        logger.exception(
            "LLM response generation failed."
        )

        raise

