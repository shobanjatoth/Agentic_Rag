


# import os
# import asyncio
# import logging
# import pandas as pd
# import cohere

# from openai import AsyncOpenAI
# from langchain_core.embeddings import Embeddings
# from ragas.llms import llm_factory
# from ragas import SingleTurnSample
# from ragas.embeddings import LangchainEmbeddingsWrapper
# from ragas.metrics.collections import (
#     Faithfulness,
#     AnswerRelevancy,
#     ContextPrecision,
#     ContextRecall,
#     AnswerCorrectness,
# )

# logger = logging.getLogger(__name__)

# GROQ_BASE_URL = "https://api.groq.com/openai/v1"
# JUDGE_MODEL = "openai/gpt-oss-20b"

# COHERE_EMBED_MODEL = os.getenv(
#     "COHERE_EMBED_MODEL",
#     "embed-v4.0",
# )
# COHERE_EMBEDDING_DIMENSION = int(
#     os.getenv("COHERE_EMBEDDING_DIMENSION", "1024")
# )

# COOLDOWN_STANDARD = 62
# COOLDOWN_MINI = 40
# GENERAL_BATCH_SIZE = 1

# CONTEXT_LIMIT = 2
# CONTEXT_TRUNCATE = 600

# # Retry config for 429 / rate-limit resilience
# MAX_RETRIES = 8
# RETRY_BASE_DELAY = 60.0
# MAX_RETRY_WAIT = 300.0


# class CohereRagasEmbeddings(Embeddings):
#     """
#     Cohere embeddings for RAGAS.

#     Uses:
#     - search_query for questions
#     - search_document for reference contexts
#     - 1024-dimensional float embeddings
#     """

#     def __init__(self, api_key: str):
#         self.client = cohere.ClientV2(api_key=api_key)

#     def _embed(self, texts: list, input_type: str) -> list:
#         response = self.client.embed(
#             model=COHERE_EMBED_MODEL,
#             texts=texts,
#             input_type=input_type,
#             output_dimension=COHERE_EMBEDDING_DIMENSION,
#             embedding_types=["float"],
#         )

#         vectors = response.embeddings.float

#         if not vectors:
#             raise ValueError("Cohere returned empty embeddings.")

#         for vector in vectors:
#             if len(vector) != COHERE_EMBEDDING_DIMENSION:
#                 raise ValueError(
#                     "Unexpected Cohere embedding dimension: "
#                     f"expected {COHERE_EMBEDDING_DIMENSION}, "
#                     f"received {len(vector)}"
#                 )

#         return [list(vector) for vector in vectors]

#     def embed_documents(self, texts: list) -> list:
#         return self._embed(texts, input_type="search_document")

#     def embed_query(self, text: str) -> list:
#         vectors = self._embed([text], input_type="search_query")
#         return vectors[0]


# def _build_judge():
#     """
#     Builds the RAGAS judge LLM using Groq
#     and the RAGAS embedding model using Cohere.
#     """

#     judge_api_key = (
#         os.getenv("JUDGE_GROQ")
#         or os.getenv("JUDGE_GROQ_API_KEY")
#         or os.getenv("GROQ_API_KEY")
#     )

#     cohere_api_key = os.getenv("COHERE_API_KEY")

#     missing_settings = []

#     if not judge_api_key:
#         missing_settings.append("JUDGE_GROQ or GROQ_API_KEY")

#     if not cohere_api_key:
#         missing_settings.append("COHERE_API_KEY")

#     if missing_settings:
#         raise ValueError(
#             "Missing evaluation configuration: "
#             + ", ".join(missing_settings)
#         )

#     groq_client = AsyncOpenAI(
#         api_key=judge_api_key,
#         base_url=GROQ_BASE_URL,
#     )

#     llm = llm_factory(
#         JUDGE_MODEL,
#         provider="openai",
#         client=groq_client,
#     )

#     cohere_embeddings = CohereRagasEmbeddings(
#         api_key=cohere_api_key,
#     )

#     embeddings = LangchainEmbeddingsWrapper(
#         cohere_embeddings
#     )

#     logger.info(
#         "RAGAS judge initialized | Groq: %s | Cohere: %s | Dimensions: %d",
#         JUDGE_MODEL,
#         COHERE_EMBED_MODEL,
#         COHERE_EMBEDDING_DIMENSION,
#     )

#     return llm, embeddings


# async def _cooldown(seconds: int, label: str, status_cb=None):
#     msg = f"{seconds}s cooldown after {label} (Groq TPM buffer)..."

#     logger.info(msg)

#     if status_cb:
#         status_cb(msg)

#     for _ in range(seconds // 10):
#         await asyncio.sleep(10)

#     if status_cb:
#         status_cb("Ready — starting next experiment.")


# def _prep_samples(golden_dataset: dict) -> list:
#     """
#     Returns only samples with actual_response populated.
#     Contexts are trimmed to CONTEXT_TRUNCATE chars and CONTEXT_LIMIT chunks.
#     """
#     valid = []

#     for s in golden_dataset["rag_samples"]:
#         response = s.get("actual_response", "").strip()

#         if not response:
#             continue

#         raw_contexts = (
#             s.get("actual_contexts")
#             or s.get("relevant_contexts")
#             or []
#         )

#         contexts = [
#             c[:CONTEXT_TRUNCATE]
#             for c in raw_contexts[:CONTEXT_LIMIT]
#         ]

#         valid.append({**s, "actual_contexts": contexts})

#     return valid


# def _score_df(metric_key: str, samples: list, scores) -> pd.DataFrame:
#     return pd.DataFrame([
#         {
#             "question": s["question"][:65],
#             metric_key: round(float(r.value), 3),
#         }
#         for s, r in zip(samples, scores)
#     ])


# async def _batched_score(
#     metric,
#     inputs: list,
#     samples: list,
#     status_cb=None,
#     label: str = "",
# ) -> list:
#     """
#     Scores in chunks of GENERAL_BATCH_SIZE with cooldowns between chunks.
#     Each individual call is retried with exponential backoff on 429 / rate-limit errors.
#     """
#     all_scores = []

#     batches = [
#         inputs[i: i + GENERAL_BATCH_SIZE]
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

#             except Exception as e:
#                 is_rate_limit = (
#                     "429" in str(e)
#                     or "rate" in str(e).lower()
#                     or "limit" in str(e).lower()
#                 )

#                 if is_rate_limit and attempt < MAX_RETRIES - 1:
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
#                         e,
#                     )
#                     raise

#     return all_scores


# async def run_all_metrics(golden_dataset: dict, status_cb=None) -> dict:
#     """
#     Runs all 6 experiments.
#     Returns dict keyed by metric name → DataFrame.
#     status_cb(message: str) is called for live UI updates.
#     """

#     judge_llm, ragas_embeddings = _build_judge()
#     samples = _prep_samples(golden_dataset)

#     if not samples:
#         raise ValueError(
#             "No samples with actual_response found. Run Phase 1 first."
#         )

#     results = {}

#     logger.info(
#         "Starting RAGAS evaluation Phase 2 with %d samples",
#         len(samples),
#     )

#     # Exp 1: Faithfulness
#     if status_cb:
#         status_cb(
#             f"Exp 1/6 — Faithfulness ({len(samples)} samples)..."
#         )

#     logger.info("Starting Faithfulness evaluation")

#     inputs = [
#         {
#             "user_input": s["question"],
#             "response": s["actual_response"],
#             "retrieved_contexts": s["actual_contexts"],
#         }
#         for s in samples
#     ]

#     scores = await _batched_score(
#         Faithfulness(llm=judge_llm),
#         inputs,
#         samples,
#         status_cb,
#         "Faithfulness",
#     )

#     df = _score_df("faithfulness", samples, scores)
#     results["faithfulness"] = df

#     logger.info(
#         "Faithfulness done | Average: %.3f",
#         df["faithfulness"].mean(),
#     )

#     await _cooldown(COOLDOWN_STANDARD, "Faithfulness", status_cb)

#     # Exp 2: Answer Relevancy
#     if status_cb:
#         status_cb(
#             f"Exp 2/6 — Answer Relevancy ({len(samples)} samples)..."
#         )

#     logger.info("Starting Answer Relevancy evaluation")

#     inputs = [
#         {
#             "user_input": s["question"],
#             "response": s["actual_response"],
#         }
#         for s in samples
#     ]

#     scores = await _batched_score(
#         AnswerRelevancy(
#             llm=judge_llm,
#             embeddings=ragas_embeddings,
#         ),
#         inputs,
#         samples,
#         status_cb,
#         "Answer Relevancy",
#     )

#     df = _score_df("answer_relevancy", samples, scores)
#     results["answer_relevancy"] = df

#     logger.info(
#         "Answer Relevancy done | Average: %.3f",
#         df["answer_relevancy"].mean(),
#     )

#     await _cooldown(COOLDOWN_STANDARD, "Answer Relevancy", status_cb)

#     # Exp 3: Context Precision
#     if status_cb:
#         status_cb(
#             f"Exp 3/6 — Context Precision ({len(samples)} samples)..."
#         )

#     logger.info("Starting Context Precision evaluation")

#     inputs = [
#         {
#             "user_input": s["question"],
#             "reference": s["reference"],
#             "retrieved_contexts": s["actual_contexts"],
#         }
#         for s in samples
#     ]

#     scores = await _batched_score(
#         ContextPrecision(llm=judge_llm),
#         inputs,
#         samples,
#         status_cb,
#         "Context Precision",
#     )

#     df = _score_df("context_precision", samples, scores)
#     results["context_precision"] = df

#     logger.info(
#         "Context Precision done | Average: %.3f",
#         df["context_precision"].mean(),
#     )

#     await _cooldown(COOLDOWN_STANDARD, "Context Precision", status_cb)

#     # Exp 4: Context Recall
#     if status_cb:
#         status_cb(
#             f"Exp 4/6 — Context Recall ({len(samples)} samples)..."
#         )

#     logger.info("Starting Context Recall evaluation")

#     inputs = [
#         {
#             "user_input": s["question"],
#             "reference": s["reference"],
#             "retrieved_contexts": s["actual_contexts"],
#         }
#         for s in samples
#     ]

#     scores = await _batched_score(
#         ContextRecall(llm=judge_llm),
#         inputs,
#         samples,
#         status_cb,
#         "Context Recall",
#     )

#     df = _score_df("context_recall", samples, scores)
#     results["context_recall"] = df

#     logger.info(
#         "Context Recall done | Average: %.3f",
#         df["context_recall"].mean(),
#     )

#     await _cooldown(COOLDOWN_STANDARD, "Context Recall", status_cb)

#     # Exp 5: Answer Correctness
#     if status_cb:
#         status_cb(
#             f"Exp 5/6 — Answer Correctness ({len(samples)} samples)..."
#         )

#     logger.info("Starting Answer Correctness evaluation")

#     inputs = [
#         {
#             "user_input": s["question"],
#             "response": s["actual_response"],
#             "reference": s["reference"],
#         }
#         for s in samples
#     ]

#     scores = await _batched_score(
#         AnswerCorrectness(
#             llm=judge_llm,
#             embeddings=ragas_embeddings,
#         ),
#         inputs,
#         samples,
#         status_cb,
#         "Answer Correctness",
#     )

#     df = _score_df("answer_correctness", samples, scores)
#     results["answer_correctness"] = df

#     logger.info(
#         "Answer Correctness done | Average: %.3f",
#         df["answer_correctness"].mean(),
#     )

#     await _cooldown(COOLDOWN_STANDARD, "Answer Correctness", status_cb)

#     # Exp 6: Tool Correctness (no LLM — pure Jaccard)
#     if status_cb:
#         status_cb("Exp 6/6 — Tool Correctness (zero LLM calls)...")

#     logger.info("Starting Tool Correctness evaluation")

#     tool_rows = []

#     for s in samples:
#         called = set(s.get("actual_tools_called") or [])
#         expected = set(s.get("expected_tools") or [])

#         union = len(called | expected)
#         score = len(called & expected) / union if union > 0 else 0.0

#         tool_rows.append({
#             "question": s["question"][:65],
#             "tool_correctness": round(score, 3),
#         })

#     df = pd.DataFrame(tool_rows)
#     results["tool_correctness"] = df

#     logger.info(
#         "Tool Correctness done | Average: %.3f",
#         df["tool_correctness"].mean(),
#     )

#     if status_cb:
#         status_cb("All 6 experiments complete!")

#     logger.info("All 6 evaluation experiments completed successfully")

#     return results













import asyncio
import logging
import os
from typing import Any

import cohere
import pandas as pd
from openai import AsyncOpenAI
from langchain_core.embeddings import Embeddings
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    Faithfulness,
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    AnswerCorrectness,
)

logger = logging.getLogger(__name__)

# Groq OpenAI-compatible endpoint.
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Read the same setting used by the application's Settings class.
# GPT-OSS 20B supports Groq structured outputs.
JUDGE_MODEL = os.getenv("JUDGE_GROQ_MODEL", "openai/gpt-oss-20b")

COHERE_EMBED_MODEL = os.getenv("COHERE_EMBED_MODEL", "embed-v4.0")
COHERE_EMBEDDING_DIMENSION = int(
    os.getenv("COHERE_EMBEDDING_DIMENSION", "1024")
)

# Evaluation pacing.
COOLDOWN_STANDARD = 62
COOLDOWN_MINI = 40
GENERAL_BATCH_SIZE = 1

# Keep evaluation context bounded to control token usage.
CONTEXT_LIMIT = 2
CONTEXT_TRUNCATE = 600

# Retry transient API/network failures. Invalid requests (400) are not retried.
MAX_RETRIES = 5
RETRY_BASE_DELAY = 30.0
MAX_RETRY_WAIT = 240.0
REQUEST_TIMEOUT = 120.0


class CohereRagasEmbeddings(Embeddings):
    """Cohere embed-v4 embeddings adapter for RAGAS."""

    def __init__(self, api_key: str):
        self.client = cohere.ClientV2(api_key=api_key)

    def _embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        if not texts:
            return []

        response = self.client.embed(
            model=COHERE_EMBED_MODEL,
            texts=texts,
            input_type=input_type,
            output_dimension=COHERE_EMBEDDING_DIMENSION,
            embedding_types=["float"],
        )

        vectors = response.embeddings.float
        if not vectors:
            raise ValueError("Cohere returned empty embeddings.")

        result = []
        for vector in vectors:
            if len(vector) != COHERE_EMBEDDING_DIMENSION:
                raise ValueError(
                    "Unexpected Cohere embedding dimension: "
                    f"expected {COHERE_EMBEDDING_DIMENSION}, "
                    f"received {len(vector)}."
                )
            result.append([float(value) for value in vector])

        return result

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, input_type="search_document")

    def embed_query(self, text: str) -> list[float]:
        vectors = self._embed([text], input_type="search_query")
        return vectors[0]


def _build_judge():
    """Build the Groq RAGAS judge and Cohere RAGAS embeddings."""

    judge_api_key = (
        os.getenv("JUDGE_GROQ_API_KEY")
        or os.getenv("JUDGE_GROQ")
        or os.getenv("GROQ_API_KEY")
    )
    cohere_api_key = os.getenv("COHERE_API_KEY")

    missing = []
    if not judge_api_key:
        missing.append("JUDGE_GROQ_API_KEY (or GROQ_API_KEY)")
    if not cohere_api_key:
        missing.append("COHERE_API_KEY")
    if missing:
        raise ValueError(
            "Missing evaluation configuration: " + ", ".join(missing)
        )

    groq_client = AsyncOpenAI(
        api_key=judge_api_key,
        base_url=GROQ_BASE_URL,
        timeout=REQUEST_TIMEOUT,
        # The evaluation retry loop below handles transient retries.
        max_retries=0,
    )

    # GPT-OSS is a reasoning model. Give it enough completion tokens for
    # reasoning plus the structured RAGAS response.
    judge_llm = llm_factory(
        JUDGE_MODEL,
        provider="openai",
        client=groq_client,
        max_tokens=4096,
        reasoning_effort="low",
    )

    cohere_embeddings = CohereRagasEmbeddings(api_key=cohere_api_key)
    ragas_embeddings = LangchainEmbeddingsWrapper(cohere_embeddings)

    logger.info(
        "RAGAS judge initialized | Groq: %s | Cohere: %s | Dimensions: %d",
        JUDGE_MODEL,
        COHERE_EMBED_MODEL,
        COHERE_EMBEDDING_DIMENSION,
    )

    return judge_llm, ragas_embeddings


async def _cooldown(seconds: int, label: str, status_cb=None) -> None:
    message = f"{seconds}s cooldown after {label} (Groq rate-limit buffer)."
    logger.info(message)

    if status_cb:
        status_cb(message)

    await asyncio.sleep(seconds)

    if status_cb:
        status_cb("Ready — starting next experiment.")


def _prep_samples(golden_dataset: dict) -> list[dict[str, Any]]:
    """
    Keep samples that have a question, reference answer, and actual response.
    Limit retrieved contexts to reduce evaluation token usage.
    """

    rag_samples = golden_dataset.get("rag_samples")
    if not isinstance(rag_samples, list):
        raise ValueError(
            "golden_dataset must contain a 'rag_samples' list."
        )

    valid = []
    invalid_indices = []

    for index, sample in enumerate(rag_samples):
        if not isinstance(sample, dict):
            invalid_indices.append(index)
            continue

        question = str(sample.get("question") or "").strip()
        response = str(sample.get("actual_response") or "").strip()
        reference = str(sample.get("reference") or "").strip()

        # Reference is required by Context Precision, Context Recall,
        # and Answer Correctness.
        if not question or not response or not reference:
            invalid_indices.append(index)
            continue

        raw_contexts = (
            sample.get("actual_contexts")
            or sample.get("relevant_contexts")
            or []
        )

        if isinstance(raw_contexts, str):
            raw_contexts = [raw_contexts]

        contexts = [
            str(context)[:CONTEXT_TRUNCATE]
            for context in raw_contexts[:CONTEXT_LIMIT]
            if context and str(context).strip()
        ]

        valid.append(
            {
                **sample,
                "question": question,
                "actual_response": response,
                "reference": reference,
                "actual_contexts": contexts,
            }
        )

    if invalid_indices:
        logger.warning(
            "Skipped %d invalid sample(s). Sample indexes: %s",
            len(invalid_indices),
            invalid_indices,
        )

    return valid


def _score_value(score: Any) -> float:
    """Extract and validate a numeric score from a RAGAS result."""

    value = getattr(score, "value", score)
    if value is None:
        raise ValueError(f"RAGAS returned an empty score: {score!r}")

    return float(value)


def _score_df(metric_key: str, samples: list[dict], scores) -> pd.DataFrame:
    if len(samples) != len(scores):
        raise ValueError(
            f"{metric_key}: expected {len(samples)} scores, "
            f"but RAGAS returned {len(scores)}."
        )

    return pd.DataFrame(
        [
            {
                "question": sample["question"][:65],
                metric_key: round(_score_value(score), 3),
            }
            for sample, score in zip(samples, scores)
        ]
    )


def _is_retryable_error(error: Exception) -> bool:
    """Return True only for rate limits and transient service/network errors."""

    message = str(error).lower()
    retry_markers = (
        "429",
        "rate limit",
        "rate_limit",
        "500",
        "502",
        "503",
        "504",
        "timeout",
        "timed out",
        "connection error",
        "temporarily unavailable",
    )
    return any(marker in message for marker in retry_markers)


async def _batched_score(
    metric,
    inputs: list[dict],
    status_cb=None,
    label: str = "",
) -> list:
    """Run one-sample batches with controlled cooldown and transient retries."""

    all_scores = []

    for index in range(0, len(inputs), GENERAL_BATCH_SIZE):
        batch = inputs[index : index + GENERAL_BATCH_SIZE]
        sample_number = index + 1

        if index > 0:
            await _cooldown(
                COOLDOWN_MINI,
                f"{label} before sample {sample_number}",
                status_cb,
            )

        for attempt in range(MAX_RETRIES):
            try:
                scores = await metric.abatch_score(batch)

                if len(scores) != len(batch):
                    raise ValueError(
                        f"{label}: RAGAS returned {len(scores)} score(s) "
                        f"for a batch of {len(batch)}."
                    )

                all_scores.extend(scores)
                break

            except Exception as error:
                retryable = _is_retryable_error(error)
                final_attempt = attempt == MAX_RETRIES - 1

                if not retryable or final_attempt:
                    logger.exception(
                        "Evaluation failed | metric=%s | sample=%d/%d",
                        label,
                        sample_number,
                        len(inputs),
                    )
                    raise

                wait_seconds = min(
                    RETRY_BASE_DELAY * (2 ** attempt),
                    MAX_RETRY_WAIT,
                )
                message = (
                    f"Temporary API error in {label}, sample "
                    f"{sample_number}/{len(inputs)}. "
                    f"Retry {attempt + 1}/{MAX_RETRIES - 1} "
                    f"in {wait_seconds:.0f}s."
                )
                logger.warning("%s Error: %s", message, error)

                if status_cb:
                    status_cb(message)

                await asyncio.sleep(wait_seconds)

    return all_scores


async def _run_metric(
    metric_name: str,
    metric,
    inputs: list[dict],
    samples: list[dict],
    results: dict,
    status_cb=None,
) -> None:
    logger.info("Starting %s evaluation", metric_name)

    if status_cb:
        status_cb(
            f"{metric_name} evaluation ({len(samples)} samples)..."
        )

    scores = await _batched_score(
        metric=metric,
        inputs=inputs,
        status_cb=status_cb,
        label=metric_name,
    )

    metric_key = metric_name.lower().replace(" ", "_")
    dataframe = _score_df(metric_key, samples, scores)
    results[metric_key] = dataframe

    logger.info(
        "%s completed | Average: %.3f",
        metric_name,
        dataframe[metric_key].mean(),
    )


async def run_all_metrics(golden_dataset: dict, status_cb=None) -> dict:
    """
    Run five RAGAS metrics and one deterministic tool-correctness metric.

    Returns a dictionary containing one DataFrame per metric.
    """

    samples = _prep_samples(golden_dataset)
    if not samples:
        raise ValueError(
            "No valid samples found. Each sample needs question, "
            "actual_response, and reference. Run Phase 1 first."
        )

    judge_llm, ragas_embeddings = _build_judge()
    results = {}

    logger.info(
        "Starting RAGAS evaluation Phase 2 with %d valid samples",
        len(samples),
    )

    # 1. Faithfulness
    faithfulness_inputs = [
        {
            "user_input": sample["question"],
            "response": sample["actual_response"],
            "retrieved_contexts": sample["actual_contexts"],
        }
        for sample in samples
    ]
    await _run_metric(
        "Faithfulness",
        Faithfulness(llm=judge_llm),
        faithfulness_inputs,
        samples,
        results,
        status_cb,
    )
    await _cooldown(COOLDOWN_STANDARD, "Faithfulness", status_cb)

    # 2. Answer Relevancy
    answer_relevancy_inputs = [
        {
            "user_input": sample["question"],
            "response": sample["actual_response"],
        }
        for sample in samples
    ]
    await _run_metric(
        "Answer Relevancy",
        AnswerRelevancy(
            llm=judge_llm,
            embeddings=ragas_embeddings,
        ),
        answer_relevancy_inputs,
        samples,
        results,
        status_cb,
    )
    await _cooldown(COOLDOWN_STANDARD, "Answer Relevancy", status_cb)

    # 3. Context Precision
    context_precision_inputs = [
        {
            "user_input": sample["question"],
            "reference": sample["reference"],
            "retrieved_contexts": sample["actual_contexts"],
        }
        for sample in samples
    ]
    await _run_metric(
        "Context Precision",
        ContextPrecision(llm=judge_llm),
        context_precision_inputs,
        samples,
        results,
        status_cb,
    )
    await _cooldown(COOLDOWN_STANDARD, "Context Precision", status_cb)

    # 4. Context Recall
    context_recall_inputs = [
        {
            "user_input": sample["question"],
            "reference": sample["reference"],
            "retrieved_contexts": sample["actual_contexts"],
        }
        for sample in samples
    ]
    await _run_metric(
        "Context Recall",
        ContextRecall(llm=judge_llm),
        context_recall_inputs,
        samples,
        results,
        status_cb,
    )
    await _cooldown(COOLDOWN_STANDARD, "Context Recall", status_cb)

    # 5. Answer Correctness
    answer_correctness_inputs = [
        {
            "user_input": sample["question"],
            "response": sample["actual_response"],
            "reference": sample["reference"],
        }
        for sample in samples
    ]
    await _run_metric(
        "Answer Correctness",
        AnswerCorrectness(
            llm=judge_llm,
            embeddings=ragas_embeddings,
        ),
        answer_correctness_inputs,
        samples,
        results,
        status_cb,
    )
    await _cooldown(COOLDOWN_STANDARD, "Answer Correctness", status_cb)

    # 6. Tool Correctness — deterministic Jaccard similarity; no LLM call.
    if status_cb:
        status_cb("Tool Correctness evaluation (no LLM calls)...")

    tool_rows = []
    for sample in samples:
        called = set(sample.get("actual_tools_called") or [])
        expected = set(sample.get("expected_tools") or [])

        union_size = len(called | expected)
        score = (
            len(called & expected) / union_size
            if union_size
            else 0.0
        )

        tool_rows.append(
            {
                "question": sample["question"][:65],
                "tool_correctness": round(score, 3),
            }
        )

    tool_dataframe = pd.DataFrame(tool_rows)
    results["tool_correctness"] = tool_dataframe

    logger.info(
        "Tool Correctness completed | Average: %.3f",
        tool_dataframe["tool_correctness"].mean(),
    )

    if status_cb:
        status_cb("All 6 evaluation experiments complete!")

    logger.info("All 6 evaluation experiments completed successfully")
    return results
