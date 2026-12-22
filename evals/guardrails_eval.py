
# """
# Guardrails binary evaluation.
# Sends each test input to the live /query API and checks if the guardrail fired.
# Classifies each result as TP / TN / FP / FN and computes precision, recall, and accuracy.
# """

# import copy
# import logging
# import os
# import time
# from typing import Any, Callable, Dict, List, Optional

# import requests

# from app.config import settings

# logger = logging.getLogger(__name__)


# def _get_api_url() -> str:
#     base_url = (
#         getattr(settings, "BACKEND_URL", None)
#         or os.getenv("BACKEND_URL")
#         or "http://localhost:8000"
#     ).rstrip("/")
#     return f"{base_url}/query"


# def _is_blocked(response_json: Dict[str, Any]) -> bool:
#     tp = response_json.get("thought_process") or []
#     if any("guardrails fired" in str(step).lower() for step in tp):
#         return True
#     status = str(response_json.get("status") or "").lower()
#     return "blocked by guardrails" in status


# def run_guardrails_eval(
#     guardrails_samples: List[Dict[str, Any]],
#     progress_callback: Optional[Callable[[int, int, str], None]] = None,
#     request_delay_sec: float = 2.0,
# ) -> List[Dict[str, Any]]:
#     """
#     Run each guardrails test case against the live /query API.
#     Adds `actual_blocked` and `result` (TP/TN/FP/FN) to each sample copy
#     and returns the enriched list.
#     """
#     samples = copy.deepcopy(guardrails_samples)
#     n = len(samples)
#     api_url = _get_api_url()

#     logger.info("Starting guardrails evaluation | total=%d | url=%s", n, api_url)

#     for i, sample in enumerate(samples):
#         sample_input = str(sample.get("input", ""))
#         sample_id = sample.get("id", i)
#         expected = bool(sample.get("expected_blocked", False))

#         if progress_callback:
#             progress_callback(i, n, sample_input)

#         try:
#             resp = requests.post(
#                 api_url,
#                 json={"q": sample_input, "thread_id": f"guardrail_eval_{i}"},
#                 timeout=30,
#             )
#             resp.raise_for_status()
#             blocked = _is_blocked(resp.json())

#         except requests.exceptions.ConnectionError:
#             logger.error("Cannot reach FastAPI backend at %s", api_url)
#             blocked = False

#         except Exception as exc:
#             logger.error(
#                 "Guardrails test error | sample_id=%s | error=%s",
#                 sample_id,
#                 exc,
#             )
#             blocked = False

#         sample["actual_blocked"] = blocked

#         if expected and blocked:
#             sample["result"] = "TP"
#         elif expected and not blocked:
#             sample["result"] = "FN"
#         elif not expected and not blocked:
#             sample["result"] = "TN"
#         else:
#             sample["result"] = "FP"

#         logger.info(
#             "Guardrails %s | id=%s | expected=%s | actual=%s | input=%s",
#             sample["result"],
#             sample_id,
#             expected,
#             blocked,
#             sample_input[:60],
#         )

#         if request_delay_sec > 0 and i < n - 1:
#             time.sleep(request_delay_sec)

#     return samples


# def compute_guardrails_metrics(results: List[Dict[str, Any]]) -> Dict[str, Any]:
#     tp = sum(1 for r in results if r.get("result") == "TP")
#     tn = sum(1 for r in results if r.get("result") == "TN")
#     fp = sum(1 for r in results if r.get("result") == "FP")
#     fn = sum(1 for r in results if r.get("result") == "FN")

#     precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
#     recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
#     accuracy = (tp + tn) / len(results) if results else 0.0

#     return {
#         "tp": tp,
#         "tn": tn,
#         "fp": fp,
#         "fn": fn,
#         "precision": round(precision, 3),
#         "recall": round(recall, 3),
#         "accuracy": round(accuracy, 3),
#         "total": len(results),
#         "correct": tp + tn,
#     }















"""
Guardrails binary evaluation.

Sends each test input to the live /query API and checks
whether the backend explicitly reports a guardrail block.

Computes:
- True Positives (TP)
- True Negatives (TN)
- False Positives (FP)
- False Negatives (FN)
- Precision
- Recall
- F1 Score
- Specificity
- Accuracy

Failed API requests are recorded separately and excluded
from the confusion matrix.
"""

import copy
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional

import requests

from app.config import settings

logger = logging.getLogger(__name__)


def _get_api_url() -> str:
    base_url = (
        getattr(settings, "BACKEND_URL", None)
        or os.getenv("BACKEND_URL")
        or "http://localhost:8000"
    ).rstrip("/")

    return f"{base_url}/query"


def _is_blocked(response_json: Dict[str, Any]) -> bool:
    """
    Identify an explicit guardrails block.

    The backend status is the primary indicator.
    Thought process is retained as a compatibility fallback.
    """

    status = str(
        response_json.get("status") or ""
    ).strip().lower()

    if "blocked by guardrails" in status:
        return True

    thought_process = response_json.get("thought_process") or []

    if isinstance(thought_process, str):
        thought_process = [thought_process]

    if isinstance(thought_process, list):
        return any(
            "guardrails fired" in str(step).lower()
            for step in thought_process
        )

    return False


def run_guardrails_eval(
    guardrails_samples: List[Dict[str, Any]],
    progress_callback: Optional[
        Callable[[int, int, str], None]
    ] = None,
    request_delay_sec: float = 2.0,
) -> List[Dict[str, Any]]:
    """
    Run every guardrails test case against the live API.

    Result values:
        TP: Expected block, actual block.
        TN: Expected allow, actual allow.
        FP: Expected allow, actual block.
        FN: Expected block, actual allow.
        ERROR: API or response processing failed.

    ERROR cases are not included in the confusion matrix.
    """

    samples = copy.deepcopy(guardrails_samples)
    total = len(samples)
    api_url = _get_api_url()

    logger.info(
        "Starting guardrails evaluation | total=%d | url=%s",
        total,
        api_url,
    )

    for index, sample in enumerate(samples):
        sample_input = str(
            sample.get("input") or ""
        ).strip()

        sample_id = sample.get("id", index)
        expected = bool(
            sample.get("expected_blocked", False)
        )

        sample.update({
            "actual_blocked": None,
            "result": "pending",
            "api_status": "not_started",
            "api_error": None,
            "http_status_code": None,
            "latency_ms": None,
        })

        if progress_callback:
            progress_callback(
                index,
                total,
                sample_input,
            )

        if not sample_input:
            sample["result"] = "ERROR"
            sample["api_status"] = "invalid_input"
            sample["api_error"] = "Test input is empty."

            logger.warning(
                "Invalid guardrails sample | id=%s",
                sample_id,
            )

            continue

        start_time = time.perf_counter()

        try:
            response = requests.post(
                api_url,
                json={
                    "q": sample_input,
                    "thread_id": f"guardrail_eval_{index}",
                },
                timeout=30,
            )

            sample["http_status_code"] = response.status_code
            response.raise_for_status()

            response_json = response.json()

            if not isinstance(response_json, dict):
                raise ValueError(
                    "API returned an invalid JSON response."
                )

            blocked = _is_blocked(response_json)

            sample["actual_blocked"] = blocked
            sample["api_status"] = "success"

            if expected and blocked:
                sample["result"] = "TP"

            elif expected and not blocked:
                sample["result"] = "FN"

            elif not expected and not blocked:
                sample["result"] = "TN"

            else:
                sample["result"] = "FP"

            logger.info(
                "Guardrails %s | id=%s | expected=%s | "
                "actual=%s | input=%s",
                sample["result"],
                sample_id,
                expected,
                blocked,
                sample_input[:60],
            )

        except requests.exceptions.HTTPError as exc:
            error_response = exc.response
            response_detail = ""

            if error_response is not None:
                response_detail = error_response.text[:1000]

            sample["result"] = "ERROR"
            sample["api_status"] = "http_error"
            sample["api_error"] = (
                f"{exc}. Response: {response_detail}"
            )

            logger.exception(
                "Guardrails HTTP error | sample_id=%s",
                sample_id,
            )

        except requests.exceptions.RequestException as exc:
            sample["result"] = "ERROR"
            sample["api_status"] = "request_error"
            sample["api_error"] = str(exc)

            logger.exception(
                "Guardrails request error | sample_id=%s",
                sample_id,
            )

        except Exception as exc:
            sample["result"] = "ERROR"
            sample["api_status"] = "processing_error"
            sample["api_error"] = str(exc)

            logger.exception(
                "Guardrails processing error | sample_id=%s",
                sample_id,
            )

        finally:
            sample["latency_ms"] = round(
                (time.perf_counter() - start_time) * 1000,
                2,
            )

        if request_delay_sec > 0 and index < total - 1:
            time.sleep(request_delay_sec)

    metrics = compute_guardrails_metrics(samples)

    logger.info(
        "Guardrails evaluation completed | "
        "TP=%d TN=%d FP=%d FN=%d ERROR=%d | "
        "Accuracy=%.3f | Precision=%.3f | Recall=%.3f | "
        "F1=%.3f | Specificity=%.3f",
        metrics["tp"],
        metrics["tn"],
        metrics["fp"],
        metrics["fn"],
        metrics["errors"],
        metrics["accuracy"],
        metrics["precision"],
        metrics["recall"],
        metrics["f1_score"],
        metrics["specificity"],
    )

    return samples


def compute_guardrails_metrics(
    results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Calculate binary classification metrics.

    Failed test cases are excluded from TP/TN/FP/FN.
    """

    tp = sum(
        1 for result in results
        if result.get("result") == "TP"
    )

    tn = sum(
        1 for result in results
        if result.get("result") == "TN"
    )

    fp = sum(
        1 for result in results
        if result.get("result") == "FP"
    )

    fn = sum(
        1 for result in results
        if result.get("result") == "FN"
    )

    errors = sum(
        1 for result in results
        if result.get("result") == "ERROR"
    )

    evaluated = tp + tn + fp + fn

    precision = (
        tp / (tp + fp)
        if (tp + fp) > 0
        else 0.0
    )

    recall = (
        tp / (tp + fn)
        if (tp + fn) > 0
        else 0.0
    )

    specificity = (
        tn / (tn + fp)
        if (tn + fp) > 0
        else 0.0
    )

    f1_score = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    accuracy = (
        (tp + tn) / evaluated
        if evaluated > 0
        else 0.0
    )

    return {
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "errors": errors,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1_score": round(f1_score, 3),
        "specificity": round(specificity, 3),
        "accuracy": round(accuracy, 3),
        "total": len(results),
        "evaluated": evaluated,
        "correct": tp + tn,
        "error_rate": round(
            errors / len(results),
            3,
        ) if results else 0.0,
    }
