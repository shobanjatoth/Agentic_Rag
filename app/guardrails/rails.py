# import logfire
# from langchain_groq import ChatGroq
# from nemoguardrails import RailsConfig, LLMRails

# from app.config import settings
# from app.guardrails.colang_rules import COLANG_CONTENT, YAML_CONTENT, RAIL_INDICATORS


# _rails: LLMRails | None = None


# def initialize_rails() -> None:
#     """
#     Build the NeMo LLMRails singleton at app startup.
#     Uses llama-3.1-8b-instant for fast intent classification at the gate —
#     the heavier llama-3.3-70b-versatile is reserved for the RAG pipeline.
#     """
#     global _rails

#     guard_llm = ChatGroq(
#         api_key=settings.GROQ_API_KEY,
#         model="llama-3.1-8b-instant",
#         temperature=0
#     )

#     config = RailsConfig.from_content(
#         colang_content=COLANG_CONTENT,
#         yaml_content=YAML_CONTENT
#     )

#     _rails = LLMRails(config, llm=guard_llm)
#     logfire.info("🛡️ NeMo Guardrails initialised (llama-3.1-8b-instant).")
    
    


# def guard(message: str) -> tuple[bool, str | None]:
#     """
#     Run a user message through the NeMo rails gate.

#     Returns:
#         (True,  rail_response) — a rail fired; return this response immediately,
#                                 skip the RAG pipeline entirely.
#         (False, None)          — message is clean; proceed to LangGraph.
#     """
#     if _rails is None:
#         logfire.warning("⚠️ Guardrails not initialised — skipping gate.")
#         return False, None

#     with logfire.span("🛡️ Guardrails Check"):
#         result = _rails.generate(messages=[{"role": "user", "content": message}])

#         # NeMo returns {'role': 'assistant', 'content': '...'} — extract text
#         content = result.get("content", "") if isinstance(result, dict) else str(result)

#         fired = any(indicator in content for indicator in RAIL_INDICATORS)

#         if fired:
#             logfire.info(f"🛡️ Guardrails fired | query='{message[:80]}'")
#             return True, content

#         logfire.info("✅ Guardrails passed.")
#         return False, None







import logging

from nemoguardrails import RailsConfig, LLMRails

from app.gateway import get_langchain_llm
from app.guardrails.colang_rules import (
    COLANG_CONTENT,
    YAML_CONTENT,
    RAIL_INDICATORS,
)


logger = logging.getLogger(__name__)

_rails: LLMRails | None = None


def initialize_rails() -> None:
    """
    Initialize the NeMo Guardrails singleton at application startup.

    Uses the Portkey-backed LangChain LLM.
    Groq is the primary provider and Gemini is the fallback,
    according to the configured Portkey gateway.
    """

    global _rails

    if _rails is not None:
        logger.info("NeMo Guardrails already initialized.")
        return

    try:
        guard_llm = get_langchain_llm(feature="guardrails")

        config = RailsConfig.from_content(
            colang_content=COLANG_CONTENT,
            yaml_content=YAML_CONTENT,
        )

        _rails = LLMRails(
            config,
            llm=guard_llm,
        )

        logger.info("NeMo Guardrails initialized successfully.")

    except Exception:
        logger.exception("NeMo Guardrails initialization failed.")
        raise


def guard(message: str) -> tuple[bool, str | None]:
    """
    Run a user message through NeMo Guardrails.

    Returns:
        (True, rail_response):
            A rail fired. Stop processing and return the response.

        (False, None):
            The message passed. Continue to LangGraph.
    """

    if _rails is None:
        raise RuntimeError(
            "NeMo Guardrails has not been initialized. "
            "Call initialize_rails() during application startup."
        )

    if not message or not message.strip():
        return False, None

    try:
        logger.info("Running NeMo Guardrails check.")

        result = _rails.generate(
            messages=[
                {
                    "role": "user",
                    "content": message,
                }
            ]
        )

        # Extract assistant response
        if isinstance(result, dict):
            content = result.get("content", "")
        else:
            content = str(result)

        content = content or ""

        # Check whether a configured rail indicator was triggered
        fired = any(
            indicator.lower() in content.lower()
            for indicator in RAIL_INDICATORS
        )

        if fired:
            logger.warning(
                "NeMo Guardrails blocked a request."
            )

            return True, content

        logger.info("NeMo Guardrails check passed.")

        return False, None

    except Exception:
        logger.exception("NeMo Guardrails execution failed.")
        raise
