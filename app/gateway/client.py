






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



















