# import os
# from dotenv import load_dotenv

# load_dotenv()


# class Settings:
#     # --- GCP Core ---
#     PROJECT_ID = os.getenv("PROJECT_ID", "dmtxpresss")
#     LOCATION = os.getenv("LOCATION", "us-central1")
#     GCP_DOC_AI_LOCATION = os.getenv("GCP_DOC_AI_LOCATION", "us")
#     GCP_DOC_AI_PROCESSOR_ID = os.getenv("GCP_DOC_AI_PROCESSOR_ID")
#     RAW_BUCKET = os.getenv("GCP_RAW_BUCKET", "dmtxpresss-rag-raw")
#     PROCESSED_BUCKET = os.getenv("GCP_PROCESSED_BUCKET", "dmtxpresss-rag-processed")

#     # --- Vector DB (Qdrant) ---
#     QDRANT_URL = os.getenv("QDRANT_CLUSTER_ENDPOINT")
#     QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
#     QDRANT_COLLECTION = "enterprise_rag"

#     # --- LLM (Groq) ---
#     GROQ_API_KEY = os.getenv("GROQ_API_KEY")
#     GROQ_FALLBACK_API_KEY = os.getenv("GROQ_FALLBACK_API_KEY")
#     GROQ_MODEL = "llama-3.3-70b-versatile"

#     # --- LLM Gateway (Portkey) ---
#     PORTKEY_API_KEY = os.getenv("PORTKEY_API_KEY")
#     PORTKEY_CONFIG_ID = os.getenv("PORTKEY_CONFIG_ID")
#     GROQ_SLUG = "rag"     
#     GROQ_SLUG_2 = "brag"  

#     # --- Guardrails (NVIDIA) ---
#     NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")

#     # --- Postgres Memory ---
#     DB_HOST = os.getenv("DB_HOST")                # /cloudsql/... (Cloud Run) or hostname (local)
#     DB_USER = os.getenv("DB_USER")
#     DB_PASS = os.getenv("DB_PASS")
#     DB_NAME = os.getenv("DB_NAME", "rag_memory")
#     LOCAL_MODE = os.getenv("LOCAL_MODE", "true").lower() == "true"

#     # --- Redis Semantic Cache ---
#     REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
#     REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
#     USE_SEMANTIC_CACHE = os.getenv("USE_SEMANTIC_CACHE", "false").lower() == "true"

#     # --- Observability ---
#     LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "true")
#     LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY")
#     LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "entreprise_rag")
#     LANGSMITH_ENDPOINT = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")

#     # --- Evals ---
#     JUDGE_GROQ = os.getenv("JUDGE_GROQ")


# # Apply LangSmith env vars for automatic LangChain tracing
# os.environ["LANGCHAIN_TRACING_V2"] = os.getenv("LANGSMITH_TRACING", "true")
# os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGSMITH_API_KEY", "")
# os.environ["LANGCHAIN_PROJECT"] = os.getenv("LANGSMITH_PROJECT", "entreprise_rag")
# os.environ["LANGCHAIN_ENDPOINT"] = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")

# settings = Settings()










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


