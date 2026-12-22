
# import logging

# from nemoguardrails import RailsConfig, LLMRails

# from app.gateway import get_langchain_llm
# from app.guardrails.colang_rules import (
#     COLANG_CONTENT,
#     YAML_CONTENT,
#     RAIL_INDICATORS,
# )


# logger = logging.getLogger(__name__)

# _rails: LLMRails | None = None


# def initialize_rails() -> None:
#     """
#     Initialize the NeMo Guardrails singleton at application startup.

#     Uses the Portkey-backed LangChain LLM.
#     Groq is the primary provider and Gemini is the fallback,
#     according to the configured Portkey gateway.
#     """

#     global _rails

#     if _rails is not None:
#         logger.info("NeMo Guardrails already initialized.")
#         return

#     try:
#         guard_llm = get_langchain_llm(feature="guardrails")

#         config = RailsConfig.from_content(
#             colang_content=COLANG_CONTENT,
#             yaml_content=YAML_CONTENT,
#         )

#         _rails = LLMRails(
#             config,
#             llm=guard_llm,
#         )

#         logger.info("NeMo Guardrails initialized successfully.")

#     except Exception:
#         logger.exception("NeMo Guardrails initialization failed.")
#         raise


# def guard(message: str) -> tuple[bool, str | None]:
#     """
#     Run a user message through NeMo Guardrails.

#     Returns:
#         (True, rail_response):
#             A rail fired. Stop processing and return the response.

#         (False, None):
#             The message passed. Continue to LangGraph.
#     """

#     if _rails is None:
#         raise RuntimeError(
#             "NeMo Guardrails has not been initialized. "
#             "Call initialize_rails() during application startup."
#         )

#     if not message or not message.strip():
#         return False, None

#     try:
#         logger.info("Running NeMo Guardrails check.")

#         result = _rails.generate(
#             messages=[
#                 {
#                     "role": "user",
#                     "content": message,
#                 }
#             ]
#         )

#         # Extract assistant response
#         if isinstance(result, dict):
#             content = result.get("content", "")
#         else:
#             content = str(result)

#         content = content or ""

#         # Check whether a configured rail indicator was triggered
#         fired = any(
#             indicator.lower() in content.lower()
#             for indicator in RAIL_INDICATORS
#         )

#         if fired:
#             logger.warning(
#                 "NeMo Guardrails blocked a request."
#             )

#             return True, content

#         logger.info("NeMo Guardrails check passed.")

#         return False, None

#     except Exception:
#         logger.exception("NeMo Guardrails execution failed.")
#         raise
















import logging
from typing import Any

from nemoguardrails import LLMRails, RailsConfig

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
    Initialize the NeMo Guardrails singleton.

    Uses Groq as the primary LLM and Gemini as the fallback,
    through the configured LangChain gateway.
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


def _extract_content(result: Any) -> str:
    """Extract assistant response text from NeMo output."""

    if isinstance(result, dict):
        content = result.get("content", "")
    elif isinstance(result, str):
        content = result
    else:
        content = getattr(result, "content", "")

    if isinstance(content, str):
        return content.strip()

    return str(content).strip() if content else ""


def _is_rail_response(content: str) -> bool:
    """
    Detect configured refusal responses.

    This is a compatibility check for the current Colang rules.
    It is not a definitive indication that an input rail fired.
    """

    normalized_content = content.casefold()

    return any(
        indicator.casefold() in normalized_content
        for indicator in RAIL_INDICATORS
    )


def guard(message: str) -> tuple[bool, str | None]:
    """
    Run a user message through NeMo Guardrails.

    Returns:
        (True, response): A configured refusal response was detected.
        (False, None): No configured refusal response was detected.

    Raises:
        RuntimeError: Guardrails has not been initialized.
        Exception: NeMo execution failed.
    """

    if _rails is None:
        raise RuntimeError(
            "NeMo Guardrails has not been initialized. "
            "Call initialize_rails() during application startup."
        )

    if not isinstance(message, str) or not message.strip():
        return False, None

    try:
        logger.info("Running NeMo Guardrails input check.")

        result = _rails.generate(
            messages=[
                {
                    "role": "user",
                    "content": message.strip(),
                }
            ]
        )

        content = _extract_content(result)

        if not content:
            logger.warning(
                "NeMo Guardrails returned an empty response."
            )
            return False, None

        if _is_rail_response(content):
            logger.warning(
                "Configured NeMo refusal response detected."
            )
            return True, content

        logger.info(
            "No configured refusal response detected."
        )

        return False, None

    except Exception:
        logger.exception(
            "NeMo Guardrails execution failed."
        )
        raise
