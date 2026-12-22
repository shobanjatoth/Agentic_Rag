
import asyncio
from collections.abc import Callable
import logging
import math
import os
from typing import Any

import cohere
import instructor
from langchain_core.embeddings import Embeddings
from openai import AsyncOpenAI
import pandas as pd

from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerCorrectness,
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    Faithfulness,
)

from app.config import settings

logger = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"

COOLDOWN_STANDARD = 62
COOLDOWN_MINI = 40
GENERAL_BATCH_SIZE = 1

CONTEXT_LIMIT = 5
CONTEXT_TRUNCATE = 1500

MAX_RETRIES = 8
RETRY_BASE_DELAY = 60.0
MAX_RETRY_WAIT = 300.0


def _get_judge_model() -> str:
    return (
        getattr(settings, "JUDGE_GROQ_MODEL", None)
        or os.getenv("JUDGE_GROQ_MODEL")
        or "openai/gpt-oss-20b"
    )


def _get_cohere_model() -> str:
    return (
        getattr(settings, "COHERE_EMBED_MODEL", None)
        or os.getenv("COHERE_EMBED_MODEL")
        or "embed-v4.0"
    )


def _get_cohere_dimension() -> int:
    raw_dim = getattr(settings, "COHERE_EMBEDDING_DIMENSION", None)

    if raw_dim is None:
        raw_dim = os.getenv("COHERE_EMBEDDING_DIMENSION", "1024")

    return int(raw_dim)


class CohereRagasEmbeddings(Embeddings):
    """Cohere embeddings for RAGAS evaluation."""

    def __init__(self, api_key: str) -> None:
        self.client = cohere.ClientV2(api_key=api_key)
        self.model = _get_cohere_model()
        self.dimension = _get_cohere_dimension()

    def _embed(
        self,
        texts: list[str],
        input_type: str,
    ) -> list[list[float]]:
        response = self.client.embed(
            model=self.model,
            texts=texts,
            input_type=input_type,
            output_dimension=self.dimension,
            embedding_types=["float"],
        )

        vectors = getattr(
            getattr(response, "embeddings", None),
            "float",
            None,
        )

        if not vectors:
            raise ValueError("Cohere returned empty embeddings.")

        normalized: list[list[float]] = []

        for vector in vectors:
            if len(vector) != self.dimension:
                raise ValueError(
                    "Unexpected Cohere embedding dimension: "
                    f"expected {self.dimension}, "
                    f"received {len(vector)}"
                )

            normalized.append([float(x) for x in vector])

        return normalized

    def embed_documents(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        return self._embed(
            texts,
            input_type="search_document",
        )

    def embed_query(self, text: str) -> list[float]:
        vectors = self._embed(
            [text],
            input_type="search_query",
        )
        return vectors[0]


def _build_judge() -> tuple[Any, Any]:
    """Build Groq evaluation LLM and Cohere evaluation embeddings."""

    judge_api_key = (
        getattr(settings, "JUDGE_GROQ_API_KEY", None)
        or os.getenv("JUDGE_GROQ")
        or os.getenv("JUDGE_GROQ_API_KEY")
        or getattr(settings, "GROQ_API_KEY", None)
        or os.getenv("GROQ_API_KEY")
    )

    cohere_api_key = (
        getattr(settings, "COHERE_API_KEY", None)
        or os.getenv("COHERE_API_KEY")
    )

    judge_model = _get_judge_model()

    missing_settings: list[str] = []

    if not judge_api_key:
        missing_settings.append(
            "JUDGE_GROQ_API_KEY or GROQ_API_KEY"
        )

    if not cohere_api_key:
        missing_settings.append("COHERE_API_KEY")

    if missing_settings:
        raise ValueError(
            "Missing evaluation configuration: "
            + ", ".join(missing_settings)
        )

    groq_client = AsyncOpenAI(
        api_key=judge_api_key,
        base_url=GROQ_BASE_URL,
    )

    llm = llm_factory(
    judge_model,
    provider="openai",
    client=groq_client,
    mode=instructor.Mode.MD_JSON,
)

    cohere_embeddings = CohereRagasEmbeddings(
        api_key=cohere_api_key
    )

    embeddings = LangchainEmbeddingsWrapper(
        cohere_embeddings
    )

    logger.info(
        "RAGAS judge initialized | Groq: %s | "
        "Cohere: %s | Dimensions: %d",
        judge_model,
        cohere_embeddings.model,
        cohere_embeddings.dimension,
    )

    return llm, embeddings


async def _cooldown(
    seconds: int,
    label: str,
    status_cb: Callable[[str], None] | None = None,
) -> None:
    if seconds <= 0:
        return

    message = (
        f"{seconds}s cooldown after {label} "
        "(Groq rate-limit buffer)..."
    )

    logger.info(message)

    if status_cb:
        status_cb(message)

    await asyncio.sleep(seconds)

    if status_cb:
        status_cb("Ready — starting next experiment.")


def _prep_samples(
    golden_dataset: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Prepare successful live API responses.

    Answer metrics can evaluate answers without retrieved contexts.
    Context metrics require actual retrieved contexts.

    Never substitute golden reference contexts for actual contexts.
    """

    answer_samples: list[dict[str, Any]] = []
    context_samples: list[dict[str, Any]] = []

    for sample in golden_dataset.get("rag_samples", []):
        if not isinstance(sample, dict):
            continue

        response = str(
            sample.get("actual_response") or ""
        ).strip()

        api_status = str(
            sample.get("api_status") or ""
        ).lower()

        cache_hit = bool(sample.get("cache_hit", False))
        blocked = bool(sample.get("blocked", False))

        # Only evaluate fresh, successful, non-blocked API answers.
        if (
            not response
            or api_status != "success"
            or cache_hit
            or blocked
        ):
            continue

        prepared = {
            **sample,
            "actual_response": response,
        }

        answer_samples.append(prepared)

        # Use actual retrieved contexts only.
        raw_contexts = sample.get("actual_contexts") or []

        if isinstance(raw_contexts, str):
            raw_contexts = [raw_contexts]

        if not isinstance(raw_contexts, (list, tuple)):
            continue

        contexts = [
            str(context).strip()[:CONTEXT_TRUNCATE]
            for context in raw_contexts
            if isinstance(context, str) and context.strip()
        ]

        contexts = contexts[:CONTEXT_LIMIT]

        if contexts:
            context_samples.append({
                **prepared,
                "actual_contexts": contexts,
            })

    return answer_samples, context_samples


def _score_df(
    metric_key: str,
    samples: list[dict[str, Any]],
    scores: list[Any],
) -> pd.DataFrame:
    """Convert RAGAS scores into a question-level DataFrame."""

    if len(samples) != len(scores):
        raise ValueError(
            f"Score count mismatch for {metric_key}: "
            f"{len(samples)} samples, {len(scores)} scores."
        )

    rows = []

    for sample, result in zip(samples, scores):
        value = float(result.value)

        if not math.isfinite(value):
            raise ValueError(
                f"Invalid score returned for {metric_key}: {value}"
            )

        rows.append({
            "question": str(
                sample.get("question", "")
            )[:65],
            metric_key: round(value, 3),
        })

    return pd.DataFrame(rows)


def _empty_metric_df(metric_key: str) -> pd.DataFrame:
    """Return an empty DataFrame when a metric has no eligible samples."""
    return pd.DataFrame(
        columns=["question", metric_key]
    )


def _is_rate_limit_error(exc: Exception) -> bool:
    message = str(exc).lower()

    rate_limit_indicators = (
        "429",
        "rate limit",
        "rate_limit",
        "too many requests",
        "tokens per minute",
        "requests per minute",
        "tpm",
        "rpm",
    )

    return any(
        indicator in message
        for indicator in rate_limit_indicators
    )


async def _batched_score(
    metric: Any,
    inputs: list[dict[str, Any]],
    status_cb: Callable[[str], None] | None = None,
    label: str = "",
) -> list[Any]:
    """Run metric scoring with batching and rate-limit retries."""

    all_scores: list[Any] = []

    batches = [
        inputs[i:i + GENERAL_BATCH_SIZE]
        for i in range(
            0,
            len(inputs),
            GENERAL_BATCH_SIZE,
        )
    ]

    for batch_index, batch in enumerate(batches):
        if batch_index > 0:
            await _cooldown(
                COOLDOWN_MINI,
                f"{label} sample {batch_index}",
                status_cb,
            )

        for attempt in range(MAX_RETRIES):
            try:
                scores = await metric.abatch_score(batch)

                if len(scores) != len(batch):
                    raise ValueError(
                        f"{label} returned {len(scores)} scores "
                        f"for {len(batch)} inputs."
                    )

                all_scores.extend(scores)
                break

            except Exception as exc:
                if (
                    _is_rate_limit_error(exc)
                    and attempt < MAX_RETRIES - 1
                ):
                    wait = min(
                        RETRY_BASE_DELAY * (2 ** attempt),
                        MAX_RETRY_WAIT,
                    )

                    message = (
                        f"Rate limit on [{label}] "
                        f"sample {batch_index + 1} "
                        f"(attempt {attempt + 1}/{MAX_RETRIES}) "
                        f"— waiting {wait:.0f}s..."
                    )

                    logger.warning(message)

                    if status_cb:
                        status_cb(message)

                    await asyncio.sleep(wait)

                else:
                    logger.error(
                        "Scoring failed on [%s]: %s",
                        label,
                        exc,
                    )
                    raise

    return all_scores


async def _run_single_metric(
    step_label: str,
    metric_key: str,
    display_label: str,
    metric_obj: Any,
    inputs: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    status_cb: Callable[[str], None] | None = None,
) -> pd.DataFrame:
    """Execute one RAGAS metric."""

    if status_cb:
        status_cb(
            f"{step_label} ({len(samples)} samples)..."
        )

    logger.info(
        "Starting %s evaluation with %d samples.",
        display_label,
        len(samples),
    )

    scores = await _batched_score(
        metric_obj,
        inputs,
        status_cb,
        display_label,
    )

    df = _score_df(
        metric_key,
        samples,
        scores,
    )

    average = (
        df[metric_key].mean()
        if not df.empty
        else float("nan")
    )

    logger.info(
        "%s completed | Average: %s",
        display_label,
        average,
    )

    return df


def _run_tool_correctness(
    samples: list[dict[str, Any]],
) -> pd.DataFrame:
    """
    Calculate Jaccard tool correctness only when an actual
    execution trace is available.
    """

    rows = []

    for sample in samples:
        if not sample.get("tool_trace_available", False):
            continue

        actual = sample.get("actual_tools_called") or []
        expected = sample.get("expected_tools") or []

        actual_tools = {
            str(tool).strip()
            for tool in actual
            if str(tool).strip()
        }

        expected_tools = {
            str(tool).strip()
            for tool in expected
            if str(tool).strip()
        }

        union = actual_tools | expected_tools
        intersection = actual_tools & expected_tools

        # Both empty means actual and expected tool usage agree.
        score = (
            len(intersection) / len(union)
            if union
            else 1.0
        )

        rows.append({
            "question": str(
                sample.get("question", "")
            )[:65],
            "tool_correctness": round(score, 3),
        })

    return pd.DataFrame(
        rows,
        columns=["question", "tool_correctness"],
    )


async def run_all_metrics(
    golden_dataset: dict[str, Any],
    status_cb: Callable[[str], None] | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Run five RAGAS metrics and one tool correctness experiment.

    Answer metrics:
        - Answer Relevancy
        - Answer Correctness

    Retrieval-context metrics:
        - Faithfulness
        - Context Precision
        - Context Recall

    Agent metric:
        - Tool Correctness
    """

    answer_samples, context_samples = _prep_samples(
        golden_dataset
    )

    if not answer_samples:
        raise ValueError(
            "No eligible live API responses found. "
            "Run the live pipeline and check API status, "
            "cache hits, and guardrail blocks."
        )

    judge_llm, ragas_embeddings = _build_judge()

    results: dict[str, pd.DataFrame] = {}

    logger.info(
        "Starting RAGAS evaluation | "
        "Answer samples: %d | Context samples: %d",
        len(answer_samples),
        len(context_samples),
    )

    # --------------------------------------------------
    # 1. Faithfulness
    # --------------------------------------------------

    if context_samples:
        results["faithfulness"] = await _run_single_metric(
            step_label="Exp 1/6 — Faithfulness",
            metric_key="faithfulness",
            display_label="Faithfulness",
            metric_obj=Faithfulness(llm=judge_llm),
            inputs=[
                {
                    "user_input": sample["question"],
                    "response": sample["actual_response"],
                    "retrieved_contexts": sample["actual_contexts"],
                }
                for sample in context_samples
            ],
            samples=context_samples,
            status_cb=status_cb,
        )
    else:
        results["faithfulness"] = _empty_metric_df(
            "faithfulness"
        )

        if status_cb:
            status_cb(
                "Faithfulness skipped: no actual retrieved contexts."
            )

    await _cooldown(
        COOLDOWN_STANDARD,
        "Faithfulness",
        status_cb,
    )

    # --------------------------------------------------
    # 2. Answer Relevancy
    # --------------------------------------------------

    results["answer_relevancy"] = await _run_single_metric(
        step_label="Exp 2/6 — Answer Relevancy",
        metric_key="answer_relevancy",
        display_label="Answer Relevancy",
        metric_obj=AnswerRelevancy(
            llm=judge_llm,
            embeddings=ragas_embeddings,
        ),
        inputs=[
            {
                "user_input": sample["question"],
                "response": sample["actual_response"],
            }
            for sample in answer_samples
        ],
        samples=answer_samples,
        status_cb=status_cb,
    )

    await _cooldown(
        COOLDOWN_STANDARD,
        "Answer Relevancy",
        status_cb,
    )

    # --------------------------------------------------
    # 3. Context Precision
    # --------------------------------------------------

    if context_samples:
        results["context_precision"] = await _run_single_metric(
            step_label="Exp 3/6 — Context Precision",
            metric_key="context_precision",
            display_label="Context Precision",
            metric_obj=ContextPrecision(llm=judge_llm),
            inputs=[
                {
                    "user_input": sample["question"],
                    "reference": sample["reference"],
                    "retrieved_contexts": sample["actual_contexts"],
                }
                for sample in context_samples
            ],
            samples=context_samples,
            status_cb=status_cb,
        )
    else:
        results["context_precision"] = _empty_metric_df(
            "context_precision"
        )

        if status_cb:
            status_cb(
                "Context Precision skipped: no actual retrieved contexts."
            )

    await _cooldown(
        COOLDOWN_STANDARD,
        "Context Precision",
        status_cb,
    )

    # --------------------------------------------------
    # 4. Context Recall
    # --------------------------------------------------

    if context_samples:
        results["context_recall"] = await _run_single_metric(
            step_label="Exp 4/6 — Context Recall",
            metric_key="context_recall",
            display_label="Context Recall",
            metric_obj=ContextRecall(llm=judge_llm),
            inputs=[
                {
                    "user_input": sample["question"],
                    "reference": sample["reference"],
                    "retrieved_contexts": sample["actual_contexts"],
                }
                for sample in context_samples
            ],
            samples=context_samples,
            status_cb=status_cb,
        )
    else:
        results["context_recall"] = _empty_metric_df(
            "context_recall"
        )

        if status_cb:
            status_cb(
                "Context Recall skipped: no actual retrieved contexts."
            )

    await _cooldown(
        COOLDOWN_STANDARD,
        "Context Recall",
        status_cb,
    )

    # --------------------------------------------------
    # 5. Answer Correctness
    # --------------------------------------------------

    results["answer_correctness"] = await _run_single_metric(
        step_label="Exp 5/6 — Answer Correctness",
        metric_key="answer_correctness",
        display_label="Answer Correctness",
        metric_obj=AnswerCorrectness(
            llm=judge_llm,
            embeddings=ragas_embeddings,
        ),
        inputs=[
            {
                "user_input": sample["question"],
                "response": sample["actual_response"],
                "reference": sample["reference"],
            }
            for sample in answer_samples
        ],
        samples=answer_samples,
        status_cb=status_cb,
    )

    await _cooldown(
        COOLDOWN_STANDARD,
        "Answer Correctness",
        status_cb,
    )

    # --------------------------------------------------
    # 6. Tool Correctness
    # --------------------------------------------------

    if status_cb:
        status_cb(
            "Exp 6/6 — Tool Correctness (zero LLM calls)..."
        )

    results["tool_correctness"] = _run_tool_correctness(
        answer_samples
    )

    if results["tool_correctness"].empty:
        logger.warning(
            "Tool Correctness unavailable: "
            "the API did not provide actual tool execution traces."
        )

        if status_cb:
            status_cb(
                "Tool Correctness unavailable: no actual tool traces."
            )
    else:
        logger.info(
            "Tool Correctness completed | Average: %.3f",
            results["tool_correctness"][
                "tool_correctness"
            ].mean(),
        )

    if status_cb:
        status_cb("All evaluation experiments completed!")

    logger.info(
        "Evaluation completed successfully."
    )

    return results


# import asyncio
# from collections.abc import Callable
# import logging
# import os
# from typing import Any

# import cohere
# from langchain_core.embeddings import Embeddings
# from openai import AsyncOpenAI
# import pandas as pd
# from ragas.embeddings import LangchainEmbeddingsWrapper
# from ragas.llms import llm_factory
# from ragas.metrics.collections import (
#     AnswerCorrectness,
#     AnswerRelevancy,
#     ContextPrecision,
#     ContextRecall,
#     Faithfulness,
# )

# from app.config import settings

# logger = logging.getLogger(__name__)

# GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# COOLDOWN_STANDARD = 62
# COOLDOWN_MINI = 40
# GENERAL_BATCH_SIZE = 1

# CONTEXT_LIMIT = 2
# CONTEXT_TRUNCATE = 600

# # Retry config for 429 / rate-limit resilience
# MAX_RETRIES = 8
# RETRY_BASE_DELAY = 60.0
# MAX_RETRY_WAIT = 300.0


# def _get_judge_model() -> str:
#     return (
#         getattr(settings, "JUDGE_GROQ_MODEL", None)
#         or os.getenv("JUDGE_GROQ_MODEL")
#         or "openai/gpt-oss-20b"
#     )


# def _get_cohere_model() -> str:
#     return (
#         getattr(settings, "COHERE_EMBED_MODEL", None)
#         or os.getenv("COHERE_EMBED_MODEL")
#         or "embed-v4.0"
#     )


# def _get_cohere_dimension() -> int:
#     raw_dim = getattr(settings, "COHERE_EMBEDDING_DIMENSION", None)
#     if raw_dim is None:
#         raw_dim = os.getenv("COHERE_EMBEDDING_DIMENSION", "1024")
#     return int(raw_dim)


# class CohereRagasEmbeddings(Embeddings):
#     """
#     Cohere embeddings for RAGAS.

#     Uses:
#     - search_query for questions
#     - search_document for reference contexts
#     - configurable float embedding dimension (default: 1024)
#     """

#     def __init__(self, api_key: str) -> None:
#         self.client = cohere.ClientV2(api_key=api_key)
#         self.model = _get_cohere_model()
#         self.dimension = _get_cohere_dimension()

#     def _embed(self, texts: list[str], input_type: str) -> list[list[float]]:
#         response = self.client.embed(
#             model=self.model,
#             texts=texts,
#             input_type=input_type,
#             output_dimension=self.dimension,
#             embedding_types=["float"],
#         )

#         vectors = getattr(getattr(response, "embeddings", None), "float", None)
#         if not vectors:
#             raise ValueError("Cohere returned empty embeddings.")

#         normalized: list[list[float]] = []
#         for vector in vectors:
#             if len(vector) != self.dimension:
#                 raise ValueError(
#                     "Unexpected Cohere embedding dimension: "
#                     f"expected {self.dimension}, received {len(vector)}"
#                 )
#             normalized.append([float(x) for x in vector])

#         return normalized

#     def embed_documents(self, texts: list[str]) -> list[list[float]]:
#         return self._embed(texts, input_type="search_document")

#     def embed_query(self, text: str) -> list[float]:
#         vectors = self._embed([text], input_type="search_query")
#         return vectors[0]


# def _build_judge() -> tuple[Any, Any]:
#     """
#     Build the RAGAS judge LLM using Groq and embeddings using Cohere.
#     """
#     judge_api_key = (
#         getattr(settings, "JUDGE_GROQ_API_KEY", None)
#         or os.getenv("JUDGE_GROQ")
#         or os.getenv("JUDGE_GROQ_API_KEY")
#         or getattr(settings, "GROQ_API_KEY", None)
#         or os.getenv("GROQ_API_KEY")
#     )
#     cohere_api_key = getattr(settings, "COHERE_API_KEY", None) or os.getenv("COHERE_API_KEY")
#     judge_model = _get_judge_model()

#     missing_settings: list[str] = []
#     if not judge_api_key:
#         missing_settings.append("JUDGE_GROQ_API_KEY or GROQ_API_KEY")
#     if not cohere_api_key:
#         missing_settings.append("COHERE_API_KEY")

#     if missing_settings:
#         raise ValueError(
#             "Missing evaluation configuration: " + ", ".join(missing_settings)
#         )

#     groq_client = AsyncOpenAI(
#         api_key=judge_api_key,
#         base_url=GROQ_BASE_URL,
#     )

#     llm = llm_factory(
#         judge_model,
#         provider="openai",
#         client=groq_client,
#     )

#     cohere_embeddings = CohereRagasEmbeddings(api_key=cohere_api_key)
#     embeddings = LangchainEmbeddingsWrapper(cohere_embeddings)

#     logger.info(
#         "RAGAS judge initialized | Groq: %s | Cohere: %s | Dimensions: %d",
#         judge_model,
#         cohere_embeddings.model,
#         cohere_embeddings.dimension,
#     )

#     return llm, embeddings


# async def _cooldown(
#     seconds: int,
#     label: str,
#     status_cb: Callable[[str], None] | None = None,
# ) -> None:
#     if seconds <= 0:
#         return

#     msg = f"{seconds}s cooldown after {label} (Groq TPM buffer)..."
#     logger.info(msg)
#     if status_cb:
#         status_cb(msg)

#     await asyncio.sleep(seconds)

#     if status_cb:
#         status_cb("Ready — starting next experiment.")


# def _prep_samples(golden_dataset: dict[str, Any]) -> list[dict[str, Any]]:
#     """
#     Return only samples with actual_response populated.
#     Contexts are trimmed to CONTEXT_TRUNCATE chars and CONTEXT_LIMIT chunks.
#     """
#     valid: list[dict[str, Any]] = []

#     for s in golden_dataset.get("rag_samples", []):
#         response = (s.get("actual_response") or "").strip()
#         if not response:
#             continue

#         raw_contexts = (
#             s.get("actual_contexts")
#             or s.get("relevant_contexts")
#             or []
#         )

#         contexts = [
#             str(c)[:CONTEXT_TRUNCATE]
#             for c in raw_contexts[:CONTEXT_LIMIT]
#         ]

#         valid.append({**s, "actual_contexts": contexts})

#     return valid


# def _score_df(metric_key: str, samples: list[dict[str, Any]], scores: list[Any]) -> pd.DataFrame:
#     return pd.DataFrame([
#         {
#             "question": str(s.get("question", ""))[:65],
#             metric_key: round(float(r.value), 3),
#         }
#         for s, r in zip(samples, scores)
#     ])


# def _is_rate_limit_error(exc: Exception) -> bool:
#     msg = str(exc).lower()
#     return "429" in msg or "rate" in msg or "limit" in msg


# async def _batched_score(
#     metric: Any,
#     inputs: list[dict[str, Any]],
#     status_cb: Callable[[str], None] | None = None,
#     label: str = "",
# ) -> list[Any]:
#     """
#     Score in chunks of GENERAL_BATCH_SIZE with cooldowns between chunks.
#     Each batch is retried with exponential backoff on rate-limit errors.
#     """
#     all_scores: list[Any] = []

#     batches = [
#         inputs[i : i + GENERAL_BATCH_SIZE]
#         for i in range(0, len(inputs), GENERAL_BATCH_SIZE)
#     ]

#     for b_idx, batch in enumerate(batches):
#         if b_idx > 0:
#             await _cooldown(
#                 COOLDOWN_MINI,
#                 f"{label} sample {b_idx}",
#                 status_cb,
#             )

#         for attempt in range(MAX_RETRIES):
#             try:
#                 scores = await metric.abatch_score(batch)
#                 all_scores.extend(scores)
#                 break
#             except Exception as exc:
#                 if _is_rate_limit_error(exc) and attempt < MAX_RETRIES - 1:
#                     wait = min(
#                         RETRY_BASE_DELAY * (2 ** attempt),
#                         MAX_RETRY_WAIT,
#                     )
#                     msg = (
#                         f"Rate limit on [{label}] sample {b_idx + 1} "
#                         f"(attempt {attempt + 1}/{MAX_RETRIES}) "
#                         f"— waiting {wait:.0f}s..."
#                     )
#                     logger.warning(msg)
#                     if status_cb:
#                         status_cb(msg)
#                     await asyncio.sleep(wait)
#                 else:
#                     logger.error(
#                         "Non-retryable error on [%s]: %s",
#                         label,
#                         exc,
#                     )
#                     raise

#     return all_scores


# async def _run_single_metric(
#     step_label: str,
#     metric_key: str,
#     display_label: str,
#     metric_obj: Any,
#     inputs: list[dict[str, Any]],
#     samples: list[dict[str, Any]],
#     status_cb: Callable[[str], None] | None = None,
# ) -> pd.DataFrame:
#     if status_cb:
#         status_cb(f"{step_label} ({len(samples)} samples)...")

#     logger.info("Starting %s evaluation", display_label)
#     scores = await _batched_score(metric_obj, inputs, status_cb, display_label)
#     df = _score_df(metric_key, samples, scores)
#     logger.info("%s done | Average: %.3f", display_label, df[metric_key].mean())
#     return df


# async def run_all_metrics(
#     golden_dataset: dict[str, Any],
#     status_cb: Callable[[str], None] | None = None,
# ) -> dict[str, pd.DataFrame]:
#     """
#     Run all 6 evaluation experiments.
#     Returns dict keyed by metric name -> DataFrame.
#     """
#     judge_llm, ragas_embeddings = _build_judge()
#     samples = _prep_samples(golden_dataset)

#     if not samples:
#         raise ValueError(
#             "No samples with actual_response found. Run Phase 1 first."
#         )

#     results: dict[str, pd.DataFrame] = {}
#     logger.info("Starting RAGAS evaluation Phase 2 with %d samples", len(samples))

#     # Exp 1: Faithfulness
#     results["faithfulness"] = await _run_single_metric(
#         step_label="Exp 1/6 — Faithfulness",
#         metric_key="faithfulness",
#         display_label="Faithfulness",
#         metric_obj=Faithfulness(llm=judge_llm),
#         inputs=[
#             {
#                 "user_input": s["question"],
#                 "response": s["actual_response"],
#                 "retrieved_contexts": s["actual_contexts"],
#             }
#             for s in samples
#         ],
#         samples=samples,
#         status_cb=status_cb,
#     )
#     await _cooldown(COOLDOWN_STANDARD, "Faithfulness", status_cb)

#     # Exp 2: Answer Relevancy
#     results["answer_relevancy"] = await _run_single_metric(
#         step_label="Exp 2/6 — Answer Relevancy",
#         metric_key="answer_relevancy",
#         display_label="Answer Relevancy",
#         metric_obj=AnswerRelevancy(llm=judge_llm, embeddings=ragas_embeddings),
#         inputs=[
#             {
#                 "user_input": s["question"],
#                 "response": s["actual_response"],
#             }
#             for s in samples
#         ],
#         samples=samples,
#         status_cb=status_cb,
#     )
#     await _cooldown(COOLDOWN_STANDARD, "Answer Relevancy", status_cb)

#     # Exp 3: Context Precision
#     results["context_precision"] = await _run_single_metric(
#         step_label="Exp 3/6 — Context Precision",
#         metric_key="context_precision",
#         display_label="Context Precision",
#         metric_obj=ContextPrecision(llm=judge_llm),
#         inputs=[
#             {
#                 "user_input": s["question"],
#                 "reference": s["reference"],
#                 "retrieved_contexts": s["actual_contexts"],
#             }
#             for s in samples
#         ],
#         samples=samples,
#         status_cb=status_cb,
#     )
#     await _cooldown(COOLDOWN_STANDARD, "Context Precision", status_cb)

#     # Exp 4: Context Recall
#     results["context_recall"] = await _run_single_metric(
#         step_label="Exp 4/6 — Context Recall",
#         metric_key="context_recall",
#         display_label="Context Recall",
#         metric_obj=ContextRecall(llm=judge_llm),
#         inputs=[
#             {
#                 "user_input": s["question"],
#                 "reference": s["reference"],
#                 "retrieved_contexts": s["actual_contexts"],
#             }
#             for s in samples
#         ],
#         samples=samples,
#         status_cb=status_cb,
#     )
#     await _cooldown(COOLDOWN_STANDARD, "Context Recall", status_cb)

#     # Exp 5: Answer Correctness
#     results["answer_correctness"] = await _run_single_metric(
#         step_label="Exp 5/6 — Answer Correctness",
#         metric_key="answer_correctness",
#         display_label="Answer Correctness",
#         metric_obj=AnswerCorrectness(llm=judge_llm, embeddings=ragas_embeddings),
#         inputs=[
#             {
#                 "user_input": s["question"],
#                 "response": s["actual_response"],
#                 "reference": s["reference"],
#             }
#             for s in samples
#         ],
#         samples=samples,
#         status_cb=status_cb,
#     )
#     await _cooldown(COOLDOWN_STANDARD, "Answer Correctness", status_cb)

#     # Exp 6: Tool Correctness (no LLM — pure Jaccard)
#     if status_cb:
#         status_cb("Exp 6/6 — Tool Correctness (zero LLM calls)...")

#     logger.info("Starting Tool Correctness evaluation")
#     tool_rows: list[dict[str, Any]] = []
#     for s in samples:
#         called = set(s.get("actual_tools_called") or [])
#         expected = set(s.get("expected_tools") or [])
#         union = len(called | expected)
#         score = (len(called & expected) / union) if union > 0 else 0.0
#         tool_rows.append({
#             "question": str(s.get("question", ""))[:65],
#             "tool_correctness": round(score, 3),
#         })

#     tool_df = pd.DataFrame(tool_rows)
#     results["tool_correctness"] = tool_df
#     logger.info("Tool Correctness done | Average: %.3f", tool_df["tool_correctness"].mean())

#     if status_cb:
#         status_cb("All 6 experiments complete!")

#     logger.info("All 6 evaluation experiments completed successfully")
#     return results