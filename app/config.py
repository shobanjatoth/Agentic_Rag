

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


class Settings:
    # ==========================================
    # APPLICATION
    # ==========================================
    APP_ENV = os.getenv("APP_ENV", "development")
    DEBUG = os.getenv("DEBUG", "false").lower() == "true"

    # ==========================================
    # GROQ - PRIMARY APPLICATION LLM
    # ==========================================
    GROQ_API_KEY = os.getenv("GROQ_API_KEY")
    GROQ_MODEL = os.getenv(
        "GROQ_MODEL",
        "llama-3.3-70b-versatile"
    )

    # ==========================================
    # GEMINI - FALLBACK APPLICATION LLM
    # ==========================================
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL = os.getenv(
        "GEMINI_MODEL",
        "gemini-2.5-flash"
    )

    # ==========================================
    # GROQ - EVALUATION JUDGE
    # ==========================================
    JUDGE_GROQ_API_KEY = os.getenv("JUDGE_GROQ_API_KEY")
    JUDGE_GROQ_MODEL = os.getenv(
        "JUDGE_GROQ_MODEL",
        "openai/gpt-oss-20b"
    )

    # ==========================================
    # COHERE - EMBEDDINGS ONLY
    # ==========================================
    COHERE_API_KEY = os.getenv("COHERE_API_KEY")
    COHERE_EMBED_MODEL = os.getenv(
        "COHERE_EMBED_MODEL",
        "embed-v4.0"
    )
    COHERE_EMBEDDING_DIMENSION = int(
        os.getenv("COHERE_EMBEDDING_DIMENSION", "1024")
    )

    # ==========================================
    # FLASHRANK - LOCAL RERANKING
    # ==========================================
    FLASHRANK_MODEL = os.getenv(
        "FLASHRANK_MODEL",
        "ms-marco-TinyBERT-L-2-v2"
    )

    # ==========================================
    # QDRANT CLOUD
    # ==========================================
    QDRANT_URL = os.getenv("QDRANT_URL")
    QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
    QDRANT_COLLECTION = os.getenv(
        "QDRANT_COLLECTION",
        "enterprise_rag_cohere"
    )

    # ==========================================
    # NEON POSTGRESQL
    # ==========================================
    DATABASE_URL = os.getenv("DATABASE_URL")

    # ==========================================
    # UPSTASH REDIS
    # ==========================================
    REDIS_URL = os.getenv("REDIS_URL")
    USE_SEMANTIC_CACHE = (
        os.getenv("USE_SEMANTIC_CACHE", "false").lower() == "true"
    )

    CACHE_DISTANCE_THRESHOLD = float(
        os.getenv("CACHE_DISTANCE_THRESHOLD", "0.15")
    )
    CACHE_TTL_SECONDS = int(
        os.getenv("CACHE_TTL_SECONDS", "3600")
    )

    # ==========================================
    # NEMO GUARDRAILS
    # ==========================================
    GUARDRAILS_ENABLED = (
        os.getenv("GUARDRAILS_ENABLED", "true").lower() == "true"
    )

    # ==========================================
    # LANGFUSE OBSERVABILITY
    # ==========================================
    LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
    LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
    LANGFUSE_HOST = os.getenv(
        "LANGFUSE_HOST",
        "https://cloud.langfuse.com"
    )

    # ==========================================
    # LOCAL FILE STORAGE
    # ==========================================
    LOCAL_STORAGE_DIR = Path(
        os.getenv("LOCAL_STORAGE_DIR", "storage")
    )
    EVAL_STORAGE_DIR = Path(
        os.getenv("EVAL_STORAGE_DIR", "storage/evaluations")
    )


settings = Settings()




































