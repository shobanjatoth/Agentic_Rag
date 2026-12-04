# import logfire
# from portkey_ai import Portkey, createHeaders, PORTKEY_GATEWAY_URL
# from langchain_openai import ChatOpenAI

# from app.config import settings


# # Production gateway config:
# #   - Fallback: primary @rag/llama-3.3-70b-versatile → @brag/llama-3.1-8b-instant on failure
# #   - Cache: semantic mode (requires Portkey Enterprise — silently falls back to simple on free/starter)
# #   - Retry: 2 attempts on rate limit / server error before triggering the fallback target
# GATEWAY_CONFIG = {
#     "strategy": {"mode": "fallback"},
#     "cache": {"mode": "simple"},
#     "retry": {
#         "attempts": 2,
#         "on_status_codes": [429, 503]
#     },
#     "targets": [
#         {"override_params": {"model": f"@{settings.GROQ_SLUG}/llama-3.3-70b-versatile"}},
#         {"override_params": {"model": f"@{settings.GROQ_SLUG_2}/llama-3.1-8b-instant"}},
#     ]
# }

# portkey_client = Portkey(
#     api_key=settings.PORTKEY_API_KEY,
#     config=GATEWAY_CONFIG
# )


# def get_langchain_llm(feature: str = "rag") -> ChatOpenAI:
#     """
#     Returns a Portkey-backed ChatOpenAI — a drop-in for ChatGroq in LangChain nodes.

#     Why ChatOpenAI and not ChatGroq:
#       Portkey is a proxy. It exposes an OpenAI-compatible endpoint at PORTKEY_GATEWAY_URL.
#       ChatGroq is hardwired to Groq's API and does not support routing through a proxy.
#       ChatOpenAI supports base_url (points at Portkey) and default_headers (passes Portkey
#       auth + config). The @rag/model-name format is Portkey-specific — Groq's own client
#       does not understand it. You are still using Groq models; Portkey is just in the middle.
#     """
#     return ChatOpenAI(
#         api_key=settings.PORTKEY_API_KEY,
#         base_url=PORTKEY_GATEWAY_URL,
#         model=f"@{settings.GROQ_SLUG}/llama-3.3-70b-versatile",
#         temperature=0,
#         default_headers=createHeaders(
#             api_key=settings.PORTKEY_API_KEY,
#             config=GATEWAY_CONFIG,
#             metadata={
#                 "feature": feature,
#                 "_user": "rag-system",
#                 "environment": "production"
#             }
#         )
#     )

# def extract_cache_status(response) -> str:
#     """
#     Pull x-portkey-cache-status from the Portkey native client response headers.
#     Tries multiple attribute paths defensively — returns 'MISS' if not found.
#     """
#     for attr in ("_raw_response", "_response", "_http_response"):
#         raw = getattr(response, attr, None)
#         if raw is not None:
#             status = getattr(raw, "headers", {}).get("x-portkey-cache-status", "")
#             if status:
#                 return status.upper()
#     return "MISS"





















# import logging

# from portkey_ai import Portkey, createHeaders, PORTKEY_GATEWAY_URL
# from langchain_openai import ChatOpenAI

# from app.config import settings


# logger = logging.getLogger(__name__)


# # --------------------------------------------------
# # 1. Portkey Gateway Configuration
# # --------------------------------------------------

# GATEWAY_CONFIG = {
#     "strategy": {
#         "mode": "fallback",
#     },
#     "cache": {
#         "mode": "simple",
#     },
#     "retry": {
#         "attempts": 2,
#         "on_status_codes": [429, 500, 502, 503, 504],
#     },
#     "targets": [
#         {
#             "override_params": {
#                 "model": (
#                     f"@{settings.GROQ_SLUG}/"
#                     f"{settings.GROQ_MODEL}"
#                 ),
#             },
#         },
#         {
#             "override_params": {
#                 "model": (
#                     f"@{settings.GEMINI_SLUG}/"
#                     f"{settings.GEMINI_MODEL}"
#                 ),
#             },
#         },
#     ],
# }


# # --------------------------------------------------
# # 2. Validate Configuration
# # --------------------------------------------------

# required_settings = {
#     "PORTKEY_API_KEY": settings.PORTKEY_API_KEY,
#     "GROQ_SLUG": settings.GROQ_SLUG,
#     "GEMINI_SLUG": settings.GEMINI_SLUG,
# }

# missing_settings = [
#     name
#     for name, value in required_settings.items()
#     if not value
# ]

# if missing_settings:
#     raise ValueError(
#         "Missing Portkey configuration: "
#         + ", ".join(missing_settings)
#     )


# # --------------------------------------------------
# # 3. Native Portkey Client
# # --------------------------------------------------

# portkey_client = Portkey(
#     api_key=settings.PORTKEY_API_KEY,
#     config=GATEWAY_CONFIG,
# )


# # --------------------------------------------------
# # 4. LangChain-Compatible Portkey LLM
# # --------------------------------------------------

# def get_langchain_llm(feature: str = "rag") -> ChatOpenAI:
#     """
#     Returns a Portkey-backed ChatOpenAI instance.

#     Used by LangGraph nodes that expect the LangChain
#     .invoke() interface.

#     Portkey handles:
#     - Groq primary model
#     - Gemini fallback model
#     - Retries
#     - Gateway caching
#     """

#     headers = createHeaders(
#         api_key=settings.PORTKEY_API_KEY,
#         config=GATEWAY_CONFIG,
#         metadata={
#             "feature": feature,
#             "_user": "rag-system",
#             "environment": settings.APP_ENV,
#         },
#     )

#     return ChatOpenAI(
#         api_key=settings.PORTKEY_API_KEY,
#         base_url=PORTKEY_GATEWAY_URL,
#         model=(
#             f"@{settings.GROQ_SLUG}/"
#             f"{settings.GROQ_MODEL}"
#         ),
#         temperature=0,
#         default_headers=headers,
#     )


# # --------------------------------------------------
# # 5. Portkey Cache Status
# # --------------------------------------------------

# def extract_cache_status(response) -> str:
#     """
#     Extracts x-portkey-cache-status from the response.

#     Returns HIT, MISS, or UNKNOWN.
#     """

#     possible_responses = [
#         getattr(response, "_raw_response", None),
#         getattr(response, "_response", None),
#         getattr(response, "_http_response", None),
#         response,
#     ]

#     for raw_response in possible_responses:

#         if raw_response is None:
#             continue

#         headers = getattr(raw_response, "headers", None)

#         if headers is None:
#             continue

#         status = headers.get(
#             "x-portkey-cache-status",
#             "",
#         )

#         if status:
#             return str(status).upper()

#     return "UNKNOWN"







import logging

from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import settings


logger = logging.getLogger(__name__)


# --------------------------------------------------
# 1. Validate Configuration
# --------------------------------------------------

required_settings = {
    "GROQ_API_KEY": settings.GROQ_API_KEY,
    "GEMINI_API_KEY": settings.GEMINI_API_KEY,
}

missing_settings = [
    name
    for name, value in required_settings.items()
    if not value
]

if missing_settings:
    raise ValueError(
        "Missing LLM configuration: "
        + ", ".join(missing_settings)
    )


# --------------------------------------------------
# 2. Create Primary Groq LLM
# --------------------------------------------------

groq_llm = ChatGroq(
    api_key=settings.GROQ_API_KEY,
    model=settings.GROQ_MODEL,
    temperature=0,
    max_retries=2,
)


# --------------------------------------------------
# 3. Create Fallback Gemini LLM
# --------------------------------------------------

gemini_llm = ChatGoogleGenerativeAI(
    google_api_key=settings.GEMINI_API_KEY,
    model=settings.GEMINI_MODEL,
    temperature=0,
)


# --------------------------------------------------
# 4. LangChain-Compatible LLM with Fallback
# --------------------------------------------------

def get_langchain_llm(feature: str = "rag"):
    """
    Returns a LangChain-compatible LLM.

    Primary:
        Groq API

    Fallback:
        Gemini API

    Gemini is invoked automatically if Groq raises
    an exception during execution.
    """

    logger.info(
        "Creating LLM chain. Feature: %s",
        feature,
    )

    return groq_llm.with_fallbacks(
        [gemini_llm]
    )


# --------------------------------------------------
# 5. Cache Status Compatibility
# --------------------------------------------------

def extract_cache_status(response) -> str:
    """
    Portkey cache is no longer used.

    Kept for compatibility with existing imports.
    """

    return "UNKNOWN"
