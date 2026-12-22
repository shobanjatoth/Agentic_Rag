

# import copy
# import json
# import logging
# import os
# import time
# import uuid

# import requests

# logger = logging.getLogger(__name__)

# API_URL = (
#     os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
#     + "/query"
# )

# REQUEST_TIMEOUT = 60
# DELAY_BETWEEN_CALLS = max(
#     0.0,
#     float(os.getenv("EVAL_DELAY_BETWEEN_CALLS", "10")),
# )


# def _extract_context_text(source) -> str:
#     """Extract document text without treating metadata as evidence."""
#     if isinstance(source, str):
#         return source.strip()

#     if isinstance(source, dict):
#         for key in (
#             "page_content",
#             "text",
#             "content",
#             "chunk",
#             "document_text",
#         ):
#             value = source.get(key)

#             if isinstance(value, str) and value.strip():
#                 return value.strip()

#         nested = source.get("document")

#         if isinstance(nested, str):
#             return nested.strip()

#         if isinstance(nested, dict):
#             return _extract_context_text(nested)

#         return ""

#     for attribute in ("page_content", "text", "content"):
#         value = getattr(source, attribute, None)

#         if isinstance(value, str) and value.strip():
#             return value.strip()

#     return ""


# def _normalize_sources(sources) -> list[str]:
#     if sources is None:
#         return []

#     if isinstance(sources, (str, dict)):
#         sources = [sources]

#     if not isinstance(sources, (list, tuple)):
#         logger.warning("Unexpected sources format: %s", type(sources).__name__)
#         return []

#     contexts = []

#     for source in sources:
#         text = _extract_context_text(source)

#         if text:
#             contexts.append(text)

#     return contexts


# def _extract_tool_trace(data: dict) -> tuple[list[str], bool]:
#     """Extract actual tool execution information, if supplied by the API."""
#     for key in ("executed_tools", "tools_used", "tool_calls"):
#         if key not in data:
#             continue

#         raw_tools = data.get(key) or []

#         if isinstance(raw_tools, str):
#             raw_tools = [raw_tools]

#         if not isinstance(raw_tools, list):
#             return [], False

#         tools = []

#         for item in raw_tools:
#             if isinstance(item, str):
#                 name = item.strip()

#             elif isinstance(item, dict):
#                 name = (
#                     item.get("name")
#                     or item.get("tool")
#                     or item.get("tool_name")
#                     or ""
#                 )
#                 name = str(name).strip()

#             else:
#                 name = ""

#             if name:
#                 tools.append(name)

#         return tools, True

#     return [], False


# def _detect_cache_hit(data: dict) -> bool:
#     """Detect cache hits from status or the backend thought process."""
#     status = str(data.get("status") or "").lower()

#     if "cache" in status:
#         return True

#     thought_process = data.get("thought_process") or []

#     if isinstance(thought_process, str):
#         thought_process = [thought_process]

#     if isinstance(thought_process, list):
#         return any(
#             "semantic cache hit" in str(step).lower()
#             or "cache hit" in str(step).lower()
#             for step in thought_process
#         )

#     return False


# def run_pipeline(
#     golden_dataset: dict,
#     progress_callback=None,
# ) -> dict:
#     """Run live API queries and enrich the golden dataset."""
#     dataset = copy.deepcopy(golden_dataset)
#     samples = dataset.get("rag_samples", [])

#     if not isinstance(samples, list):
#         raise ValueError("rag_samples must be a list.")

#     if not all(isinstance(sample, dict) for sample in samples):
#         raise ValueError("Every rag_samples entry must be a JSON object.")

#     total = len(samples)
#     run_id = str(uuid.uuid4())

#     logger.info(
#         "Starting evaluation run %s with %d samples.",
#         run_id,
#         total,
#     )

#     for index, sample in enumerate(samples):
#         question = str(sample.get("question") or "").strip()

#         sample.update({
#             "actual_response": "",
#             "actual_contexts": [],
#             "actual_tools_called": [],
#             "tool_trace_available": False,
#             "api_status": "not_started",
#             "api_error": None,
#             "cache_hit": False,
#             "actual_sources_count": 0,
#         })

#         if progress_callback:
#             progress_callback(index, total, question, "calling")

#         if not question:
#             sample["api_status"] = "invalid_question"
#             sample["api_error"] = "Question is empty."

#             if progress_callback:
#                 progress_callback(index, total, question, "done", "")

#             continue

#         thread_id = f"eval_{run_id}_{index}"

#         try:
#             response = requests.post(
#                 API_URL,
#                 json={
#                     "q": question,
#                     "thread_id": thread_id,
#                 },
#                 timeout=REQUEST_TIMEOUT,
#             )

#             response.raise_for_status()
#             data = response.json()

#             if not isinstance(data, dict):
#                 raise ValueError("API returned an invalid JSON response.")

#             api_status = str(data.get("status") or "").lower()

#             if api_status == "error":
#                 raise RuntimeError(
#                     "Backend reported an execution error: "
#                     + str(data.get("answer") or "Unknown backend error")
#                 )

#             answer = data.get("answer")

#             if not isinstance(answer, str) or not answer.strip():
#                 raise ValueError("API returned an empty answer.")

#             sources = data.get("sources")

#             if sources is None:
#                 sources = []

#             contexts = _normalize_sources(sources)

#             if isinstance(sources, (list, tuple)):
#                 source_count = len(sources)
#             elif isinstance(sources, (str, dict)):
#                 source_count = 1
#             else:
#                 source_count = 0

#             tools, trace_available = _extract_tool_trace(data)

#             sample["actual_response"] = answer.strip()
#             sample["actual_contexts"] = contexts
#             sample["actual_tools_called"] = tools
#             sample["tool_trace_available"] = trace_available
#             sample["actual_sources_count"] = source_count
#             sample["cache_hit"] = _detect_cache_hit(data)
#             sample["api_status"] = "success"

#             logger.info(
#                 "Sample %s succeeded. Answer chars=%d, "
#                 "sources=%d, usable contexts=%d, cache_hit=%s, "
#                 "tool_trace_available=%s.",
#                 sample.get("id", index),
#                 len(answer),
#                 source_count,
#                 len(contexts),
#                 sample["cache_hit"],
#                 trace_available,
#             )

#         except requests.exceptions.HTTPError as exc:
#             error_response = exc.response
#             response_detail = ""

#             if error_response is not None:
#                 response_detail = error_response.text[:1000]

#             sample["api_status"] = "http_error"
#             sample["api_error"] = (
#                 f"{exc}. Response: {response_detail}"
#             )

#             logger.exception(
#                 "HTTP error for sample %s.",
#                 sample.get("id", index),
#             )

#         except requests.exceptions.RequestException as exc:
#             sample["api_status"] = "request_error"
#             sample["api_error"] = str(exc)

#             logger.exception(
#                 "API request failed for sample %s.",
#                 sample.get("id", index),
#             )

#         except Exception as exc:
#             sample["api_status"] = "processing_error"
#             sample["api_error"] = str(exc)

#             logger.exception(
#                 "Evaluation sample %s failed.",
#                 sample.get("id", index),
#             )

#         if progress_callback:
#             progress_callback(
#                 index,
#                 total,
#                 question,
#                 "done",
#                 sample["actual_response"],
#             )

#         if index < total - 1 and DELAY_BETWEEN_CALLS > 0:
#             time.sleep(DELAY_BETWEEN_CALLS)

#     successful = sum(
#         sample.get("api_status") == "success"
#         for sample in samples
#     )

#     dataset["evaluation_run_id"] = run_id
#     dataset["pipeline_summary"] = {
#         "total": total,
#         "successful": successful,
#         "failed": total - successful,
#     }

#     logger.info(
#         "Pipeline run %s finished: %d/%d successful.",
#         run_id,
#         successful,
#         total,
#     )

#     return dataset


# def save_results(dataset: dict, path: str) -> None:
#     directory = os.path.dirname(os.path.abspath(path))
#     os.makedirs(directory, exist_ok=True)

#     with open(path, "w", encoding="utf-8") as file:
#         json.dump(
#             dataset,
#             file,
#             indent=2,
#             ensure_ascii=False,
#         )


# def load_golden_dataset() -> dict:
#     golden_path = os.path.join(
#         os.path.dirname(__file__),
#         "golden_dataset.json",
#     )

#     with open(golden_path, "r", encoding="utf-8") as file:
#         dataset = json.load(file)

#     if not isinstance(dataset, dict):
#         raise ValueError("golden_dataset.json must contain a JSON object.")

#     if not isinstance(dataset.get("rag_samples"), list):
#         raise ValueError("golden_dataset.json must contain a rag_samples list.")

#     if not isinstance(dataset.get("guardrails_samples"), list):
#         raise ValueError(
#             "golden_dataset.json must contain a guardrails_samples list."
#         )

#     return dataset















# import copy
# import json
# import logging
# import os
# import time
# import uuid

# import requests

# logger = logging.getLogger(__name__)

# API_URL = (
#     os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
#     + "/query"
# )

# REQUEST_TIMEOUT = 60
# DELAY_BETWEEN_CALLS = max(
#     0.0,
#     float(os.getenv("EVAL_DELAY_BETWEEN_CALLS", "10")),
# )


# def _extract_context_text(source) -> str:
#     """Extract document text without treating metadata as evidence."""
#     if isinstance(source, str):
#         return source.strip()

#     if isinstance(source, dict):
#         for key in (
#             "page_content",
#             "text",
#             "content",
#             "chunk",
#             "document_text",
#         ):
#             value = source.get(key)

#             if isinstance(value, str) and value.strip():
#                 return value.strip()

#         nested = source.get("document")

#         if isinstance(nested, str):
#             return nested.strip()

#         if isinstance(nested, dict):
#             return _extract_context_text(nested)

#         return ""

#     for attribute in ("page_content", "text", "content"):
#         value = getattr(source, attribute, None)

#         if isinstance(value, str) and value.strip():
#             return value.strip()

#     return ""


# def _normalize_sources(sources) -> list[str]:
#     """Convert API sources into clean context strings."""
#     if sources is None:
#         return []

#     if isinstance(sources, (str, dict)):
#         sources = [sources]

#     if not isinstance(sources, (list, tuple)):
#         logger.warning(
#             "Unexpected sources format: %s",
#             type(sources).__name__,
#         )
#         return []

#     contexts = []

#     for source in sources:
#         text = _extract_context_text(source)

#         if text:
#             contexts.append(text)

#     return contexts


# def _extract_tool_trace(data: dict) -> tuple[list[str], bool]:
#     """Extract actual tool execution information, if supplied by the API."""
#     for key in ("executed_tools", "tools_used", "tool_calls"):
#         if key not in data:
#             continue

#         raw_tools = data.get(key) or []

#         if isinstance(raw_tools, str):
#             raw_tools = [raw_tools]

#         if not isinstance(raw_tools, list):
#             return [], False

#         tools = []

#         for item in raw_tools:
#             if isinstance(item, str):
#                 name = item.strip()

#             elif isinstance(item, dict):
#                 name = (
#                     item.get("name")
#                     or item.get("tool")
#                     or item.get("tool_name")
#                     or ""
#                 )
#                 name = str(name).strip()

#             else:
#                 name = ""

#             if name:
#                 tools.append(name)

#         return tools, True

#     return [], False


# def _detect_cache_hit(data: dict) -> bool:
#     """Detect cache hits from the backend status or thought process."""
#     status = str(data.get("status") or "").lower()

#     if "cache" in status:
#         return True

#     thought_process = data.get("thought_process") or []

#     if isinstance(thought_process, str):
#         thought_process = [thought_process]

#     if isinstance(thought_process, list):
#         return any(
#             "semantic cache hit" in str(step).lower()
#             or "cache hit" in str(step).lower()
#             for step in thought_process
#         )

#     return False


# def _detect_blocked(data: dict) -> bool:
#     """Identify requests explicitly blocked by backend guardrails."""
#     status = str(data.get("status") or "").strip().lower()

#     return "blocked by guardrails" in status


# def run_pipeline(
#     golden_dataset: dict,
#     progress_callback=None,
# ) -> dict:
#     """Run live API queries and enrich the golden dataset."""
#     dataset = copy.deepcopy(golden_dataset)
#     samples = dataset.get("rag_samples", [])

#     if not isinstance(samples, list):
#         raise ValueError("rag_samples must be a list.")

#     if not all(isinstance(sample, dict) for sample in samples):
#         raise ValueError(
#             "Every rag_samples entry must be a JSON object."
#         )

#     total = len(samples)
#     run_id = str(uuid.uuid4())

#     logger.info(
#         "Starting evaluation run %s with %d samples.",
#         run_id,
#         total,
#     )

#     for index, sample in enumerate(samples):
#         question = str(sample.get("question") or "").strip()

#         # Reset all runtime evaluation fields.
#         sample.update({
#             "actual_response": "",
#             "actual_contexts": [],
#             "actual_tools_called": [],
#             "tool_trace_available": False,
#             "api_status": "not_started",
#             "api_error": None,
#             "http_status_code": None,
#             "backend_status": None,
#             "latency_ms": None,
#             "cache_hit": False,
#             "blocked": False,
#             "actual_sources_count": 0,
#             "retrieval_success": False,
#         })

#         if progress_callback:
#             progress_callback(
#                 index,
#                 total,
#                 question,
#                 "calling",
#             )

#         if not question:
#             sample["api_status"] = "invalid_question"
#             sample["api_error"] = "Question is empty."

#             if progress_callback:
#                 progress_callback(
#                     index,
#                     total,
#                     question,
#                     "done",
#                     "",
#                 )

#             continue

#         thread_id = f"eval_{run_id}_{index}"
#         start_time = time.perf_counter()

#         try:
#             response = requests.post(
#                 API_URL,
#                 json={
#                     "q": question,
#                     "thread_id": thread_id,
#                 },
#                 timeout=REQUEST_TIMEOUT,
#             )

#             sample["http_status_code"] = response.status_code
#             response.raise_for_status()

#             data = response.json()

#             if not isinstance(data, dict):
#                 raise ValueError(
#                     "API returned an invalid JSON response."
#                 )

#             backend_status = str(
#                 data.get("status") or ""
#             ).strip()

#             sample["backend_status"] = backend_status

#             if backend_status.lower() == "error":
#                 raise RuntimeError(
#                     "Backend reported an execution error: "
#                     + str(
#                         data.get("answer")
#                         or "Unknown backend error"
#                     )
#                 )

#             answer = data.get("answer")

#             if not isinstance(answer, str) or not answer.strip():
#                 raise ValueError(
#                     "API returned an empty answer."
#                 )

#             sources = data.get("sources") or []
#             contexts = _normalize_sources(sources)

#             if isinstance(sources, (list, tuple)):
#                 source_count = len(sources)
#             elif isinstance(sources, (str, dict)):
#                 source_count = 1
#             else:
#                 source_count = 0

#             tools, trace_available = _extract_tool_trace(data)
#             cache_hit = _detect_cache_hit(data)
#             blocked = _detect_blocked(data)

#             sample["actual_response"] = answer.strip()
#             sample["actual_contexts"] = contexts
#             sample["actual_tools_called"] = tools
#             sample["tool_trace_available"] = trace_available
#             sample["actual_sources_count"] = source_count
#             sample["cache_hit"] = cache_hit
#             sample["blocked"] = blocked

#             # A fresh retrieval requires usable contexts.
#             # Cached and guardrail-blocked requests are excluded.
#             sample["retrieval_success"] = (
#                 bool(contexts)
#                 and not cache_hit
#                 and not blocked
#             )

#             sample["api_status"] = "success"

#             logger.info(
#                 "Sample %s completed. Answer chars=%d, "
#                 "sources=%d, contexts=%d, cache_hit=%s, "
#                 "blocked=%s, retrieval_success=%s, "
#                 "tool_trace_available=%s.",
#                 sample.get("id", index),
#                 len(answer),
#                 source_count,
#                 len(contexts),
#                 cache_hit,
#                 blocked,
#                 sample["retrieval_success"],
#                 trace_available,
#             )

#         except requests.exceptions.HTTPError as exc:
#             error_response = exc.response
#             response_detail = ""

#             if error_response is not None:
#                 response_detail = error_response.text[:1000]

#             sample["api_status"] = "http_error"
#             sample["api_error"] = (
#                 f"{exc}. Response: {response_detail}"
#             )

#             logger.exception(
#                 "HTTP error for sample %s.",
#                 sample.get("id", index),
#             )

#         except requests.exceptions.RequestException as exc:
#             sample["api_status"] = "request_error"
#             sample["api_error"] = str(exc)

#             logger.exception(
#                 "API request failed for sample %s.",
#                 sample.get("id", index),
#             )

#         except Exception as exc:
#             sample["api_status"] = "processing_error"
#             sample["api_error"] = str(exc)

#             logger.exception(
#                 "Evaluation sample %s failed.",
#                 sample.get("id", index),
#             )

#         finally:
#             sample["latency_ms"] = round(
#                 (time.perf_counter() - start_time) * 1000,
#                 2,
#             )

#         if progress_callback:
#             progress_callback(
#                 index,
#                 total,
#                 question,
#                 "done",
#                 sample["actual_response"],
#             )

#         if index < total - 1 and DELAY_BETWEEN_CALLS > 0:
#             time.sleep(DELAY_BETWEEN_CALLS)

#     successful = sum(
#         sample.get("api_status") == "success"
#         for sample in samples
#     )

#     failed = total - successful

#     cache_hits = sum(
#         sample.get("cache_hit", False)
#         for sample in samples
#     )

#     blocked_requests = sum(
#         sample.get("blocked", False)
#         for sample in samples
#     )

#     retrieval_successful = sum(
#         sample.get("retrieval_success", False)
#         for sample in samples
#     )

#     latency_values = [
#         sample["latency_ms"]
#         for sample in samples
#         if isinstance(sample.get("latency_ms"), (int, float))
#     ]

#     dataset["evaluation_run_id"] = run_id

#     dataset["pipeline_summary"] = {
#         "total": total,
#         "successful": successful,
#         "failed": failed,
#         "cache_hits": cache_hits,
#         "blocked_requests": blocked_requests,
#         "retrieval_successful": retrieval_successful,
#         "retrieval_failed": successful - cache_hits
#         - blocked_requests - retrieval_successful,
#         "average_latency_ms": (
#             round(sum(latency_values) / len(latency_values), 2)
#             if latency_values else None
#         ),
#     }

#     logger.info(
#         "Pipeline run %s finished: %d/%d successful, "
#         "%d cache hits, %d blocked, %d retrievals successful.",
#         run_id,
#         successful,
#         total,
#         cache_hits,
#         blocked_requests,
#         retrieval_successful,
#     )

#     return dataset


# def save_results(dataset: dict, path: str) -> None:
#     """Save enriched evaluation results as JSON."""
#     directory = os.path.dirname(os.path.abspath(path))
#     os.makedirs(directory, exist_ok=True)

#     with open(path, "w", encoding="utf-8") as file:
#         json.dump(
#             dataset,
#             file,
#             indent=2,
#             ensure_ascii=False,
#         )


# def load_golden_dataset() -> dict:
#     """Load and validate the golden evaluation dataset."""
#     golden_path = os.path.join(
#         os.path.dirname(__file__),
#         "golden_dataset.json",
#     )

#     with open(golden_path, "r", encoding="utf-8") as file:
#         dataset = json.load(file)

#     if not isinstance(dataset, dict):
#         raise ValueError(
#             "golden_dataset.json must contain a JSON object."
#         )

#     if not isinstance(dataset.get("rag_samples"), list):
#         raise ValueError(
#             "golden_dataset.json must contain a rag_samples list."
#         )

#     if not isinstance(dataset.get("guardrails_samples"), list):
#         raise ValueError(
#             "golden_dataset.json must contain a guardrails_samples list."
#         )

#     return dataset













import copy
import json
import logging
import os
import time
import uuid

import requests

logger = logging.getLogger(__name__)

API_URL = (
    os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
    + "/query"
)

REQUEST_TIMEOUT = 60
DELAY_BETWEEN_CALLS = max(
    0.0,
    float(os.getenv("EVAL_DELAY_BETWEEN_CALLS", "10")),
)


def _extract_context_text(source) -> str:
    """Extract document text without treating metadata as evidence."""
    if isinstance(source, str):
        return source.strip()

    if isinstance(source, dict):
        for key in (
            "page_content",
            "text",
            "content",
            "chunk",
            "document_text",
        ):
            value = source.get(key)

            if isinstance(value, str) and value.strip():
                return value.strip()

        nested = source.get("document")

        if isinstance(nested, str):
            return nested.strip()

        if isinstance(nested, dict):
            return _extract_context_text(nested)

        return ""

    for attribute in ("page_content", "text", "content"):
        value = getattr(source, attribute, None)

        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


def _normalize_sources(sources) -> list[str]:
    """Convert API sources into clean context strings."""
    if sources is None:
        return []

    if isinstance(sources, (str, dict)):
        sources = [sources]

    if not isinstance(sources, (list, tuple)):
        logger.warning(
            "Unexpected sources format: %s",
            type(sources).__name__,
        )
        return []

    contexts = []

    for source in sources:
        text = _extract_context_text(source)

        if text:
            contexts.append(text)

    return contexts


def _extract_tool_trace(data: dict) -> tuple[list[str], bool]:
    """Extract actual tool execution information, if supplied by the API."""
    for key in ("executed_tools", "tools_used", "tool_calls"):
        if key not in data:
            continue

        raw_tools = data.get(key) or []

        if isinstance(raw_tools, str):
            raw_tools = [raw_tools]

        if not isinstance(raw_tools, list):
            return [], False

        tools = []

        for item in raw_tools:
            if isinstance(item, str):
                name = item.strip()

            elif isinstance(item, dict):
                name = (
                    item.get("name")
                    or item.get("tool")
                    or item.get("tool_name")
                    or ""
                )
                name = str(name).strip()

            else:
                name = ""

            if name:
                tools.append(name)

        return tools, True

    return [], False


def _detect_cache_hit(data: dict) -> bool:
    """Detect cache hits from the backend status or thought process."""
    status = str(data.get("status") or "").lower()

    if "cache" in status:
        return True

    thought_process = data.get("thought_process") or []

    if isinstance(thought_process, str):
        thought_process = [thought_process]

    if isinstance(thought_process, list):
        return any(
            "semantic cache hit" in str(step).lower()
            or "cache hit" in str(step).lower()
            for step in thought_process
        )

    return False


def _detect_blocked(data: dict) -> bool:
    """Identify requests explicitly blocked by backend guardrails."""
    status = str(data.get("status") or "").strip().lower()

    return "blocked by guardrails" in status


def run_pipeline(
    golden_dataset: dict,
    progress_callback=None,
) -> dict:
    """Run live API queries without semantic cache and enrich the dataset."""
    dataset = copy.deepcopy(golden_dataset)
    samples = dataset.get("rag_samples", [])

    if not isinstance(samples, list):
        raise ValueError("rag_samples must be a list.")

    if not all(isinstance(sample, dict) for sample in samples):
        raise ValueError(
            "Every rag_samples entry must be a JSON object."
        )

    total = len(samples)
    run_id = str(uuid.uuid4())

    logger.info(
        "Starting evaluation run %s with %d samples.",
        run_id,
        total,
    )

    for index, sample in enumerate(samples):
        question = str(sample.get("question") or "").strip()

        sample.update({
            "actual_response": "",
            "actual_contexts": [],
            "actual_tools_called": [],
            "tool_trace_available": False,
            "api_status": "not_started",
            "api_error": None,
            "http_status_code": None,
            "backend_status": None,
            "latency_ms": None,
            "cache_hit": False,
            "blocked": False,
            "actual_sources_count": 0,
            "retrieval_success": False,
        })

        if progress_callback:
            progress_callback(
                index,
                total,
                question,
                "calling",
            )

        if not question:
            sample["api_status"] = "invalid_question"
            sample["api_error"] = "Question is empty."

            if progress_callback:
                progress_callback(
                    index,
                    total,
                    question,
                    "done",
                    "",
                )

            continue

        thread_id = f"eval_{run_id}_{index}"
        start_time = time.perf_counter()

        try:
            response = requests.post(
                API_URL,
                json={
                    "q": question,
                    "thread_id": thread_id,
                    "bypass_cache": True,
                },
                timeout=REQUEST_TIMEOUT,
            )

            sample["http_status_code"] = response.status_code
            response.raise_for_status()

            data = response.json()

            if not isinstance(data, dict):
                raise ValueError(
                    "API returned an invalid JSON response."
                )

            backend_status = str(
                data.get("status") or ""
            ).strip()

            sample["backend_status"] = backend_status

            if backend_status.lower() == "error":
                raise RuntimeError(
                    "Backend reported an execution error: "
                    + str(
                        data.get("answer")
                        or "Unknown backend error"
                    )
                )

            answer = data.get("answer")

            if not isinstance(answer, str) or not answer.strip():
                raise ValueError(
                    "API returned an empty answer."
                )

            sources = data.get("sources") or []
            contexts = _normalize_sources(sources)

            if isinstance(sources, (list, tuple)):
                source_count = len(sources)
            elif isinstance(sources, (str, dict)):
                source_count = 1
            else:
                source_count = 0

            tools, trace_available = _extract_tool_trace(data)
            cache_hit = _detect_cache_hit(data)
            blocked = _detect_blocked(data)

            sample["actual_response"] = answer.strip()
            sample["actual_contexts"] = contexts
            sample["actual_tools_called"] = tools
            sample["tool_trace_available"] = trace_available
            sample["actual_sources_count"] = source_count
            sample["cache_hit"] = cache_hit
            sample["blocked"] = blocked

            sample["retrieval_success"] = (
                bool(contexts)
                and not cache_hit
                and not blocked
            )

            sample["api_status"] = "success"

            logger.info(
                "Sample %s completed. Answer chars=%d, "
                "sources=%d, contexts=%d, cache_hit=%s, "
                "blocked=%s, retrieval_success=%s, "
                "tool_trace_available=%s.",
                sample.get("id", index),
                len(answer),
                source_count,
                len(contexts),
                cache_hit,
                blocked,
                sample["retrieval_success"],
                trace_available,
            )

        except requests.exceptions.HTTPError as exc:
            error_response = exc.response
            response_detail = ""

            if error_response is not None:
                response_detail = error_response.text[:1000]

            sample["api_status"] = "http_error"
            sample["api_error"] = (
                f"{exc}. Response: {response_detail}"
            )

            logger.exception(
                "HTTP error for sample %s.",
                sample.get("id", index),
            )

        except requests.exceptions.RequestException as exc:
            sample["api_status"] = "request_error"
            sample["api_error"] = str(exc)

            logger.exception(
                "API request failed for sample %s.",
                sample.get("id", index),
            )

        except Exception as exc:
            sample["api_status"] = "processing_error"
            sample["api_error"] = str(exc)

            logger.exception(
                "Evaluation sample %s failed.",
                sample.get("id", index),
            )

        finally:
            sample["latency_ms"] = round(
                (time.perf_counter() - start_time) * 1000,
                2,
            )

        if progress_callback:
            progress_callback(
                index,
                total,
                question,
                "done",
                sample["actual_response"],
            )

        if index < total - 1 and DELAY_BETWEEN_CALLS > 0:
            time.sleep(DELAY_BETWEEN_CALLS)

    successful = sum(
        sample.get("api_status") == "success"
        for sample in samples
    )

    failed = total - successful

    cache_hits = sum(
        sample.get("cache_hit", False)
        for sample in samples
    )

    blocked_requests = sum(
        sample.get("blocked", False)
        for sample in samples
    )

    retrieval_successful = sum(
        sample.get("retrieval_success", False)
        for sample in samples
    )

    latency_values = [
        sample["latency_ms"]
        for sample in samples
        if isinstance(sample.get("latency_ms"), (int, float))
    ]

    dataset["evaluation_run_id"] = run_id

    dataset["pipeline_summary"] = {
        "total": total,
        "successful": successful,
        "failed": failed,
        "cache_hits": cache_hits,
        "blocked_requests": blocked_requests,
        "retrieval_successful": retrieval_successful,
        "retrieval_failed": max(
            0,
            successful
            - cache_hits
            - blocked_requests
            - retrieval_successful,
        ),
        "average_latency_ms": (
            round(sum(latency_values) / len(latency_values), 2)
            if latency_values else None
        ),
    }

    logger.info(
        "Pipeline run %s finished: %d/%d successful, "
        "%d cache hits, %d blocked, %d retrievals successful.",
        run_id,
        successful,
        total,
        cache_hits,
        blocked_requests,
        retrieval_successful,
    )

    return dataset


def save_results(dataset: dict, path: str) -> None:
    """Save enriched evaluation results as JSON."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        json.dump(
            dataset,
            file,
            indent=2,
            ensure_ascii=False,
        )


def load_golden_dataset() -> dict:
    """Load and validate the golden evaluation dataset."""
    golden_path = os.path.join(
        os.path.dirname(__file__),
        "golden_dataset.json",
    )

    with open(golden_path, "r", encoding="utf-8") as file:
        dataset = json.load(file)

    if not isinstance(dataset, dict):
        raise ValueError(
            "golden_dataset.json must contain a JSON object."
        )

    if not isinstance(dataset.get("rag_samples"), list):
        raise ValueError(
            "golden_dataset.json must contain a rag_samples list."
        )

    if not isinstance(dataset.get("guardrails_samples"), list):
        raise ValueError(
            "golden_dataset.json must contain a guardrails_samples list."
        )

    return dataset
