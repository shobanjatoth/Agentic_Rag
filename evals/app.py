
import os
import asyncio
from pathlib import Path
import sys
from typing import Any, Coroutine, TypeVar

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import nest_asyncio
import pandas as pd
import streamlit as st

nest_asyncio.apply()

from app.config import settings
from evals.guardrails_eval import (
    compute_guardrails_metrics,
    run_guardrails_eval,
)
from evals.metrics import run_all_metrics
from evals.pipeline import load_golden_dataset, run_pipeline
from evals.store import list_eval_runs, load_eval_run, save_eval_run


T = TypeVar("T")


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

METRIC_DISPLAY_NAMES = {
    "faithfulness": "Faithfulness",
    "answer_relevancy": "Answer Relevancy",
    "context_precision": "Context Precision",
    "context_recall": "Context Recall",
    "answer_correctness": "Answer Correctness",
    "tool_correctness": "Tool Correctness",
}

METRIC_DESCRIPTIONS = {
    "faithfulness": "Measures whether the answer is supported by retrieved context.",
    "answer_relevancy": "Measures how relevant the answer is to the question.",
    "context_precision": "Measures whether relevant retrieved context is ranked highly.",
    "context_recall": "Measures how much reference information was retrieved.",
    "answer_correctness": "Measures similarity and correctness against the reference answer.",
    "tool_correctness": "Measures whether expected and actual tool selections match.",
}


# ---------------------------------------------------------
# Page configuration
# ---------------------------------------------------------

st.set_page_config(
    page_title="Enterprise RAG | Evaluation Center",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------
# Professional styling
# ---------------------------------------------------------

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 2rem;
        padding-bottom: 3rem;
        max-width: 1500px;
    }

    [data-testid="stMetric"] {
        background: rgba(128, 128, 128, 0.07);
        border: 1px solid rgba(128, 128, 128, 0.18);
        padding: 16px;
        border-radius: 12px;
    }

    [data-testid="stMetricLabel"] {
        font-weight: 600;
    }

    .section-caption {
        color: #8b949e;
        font-size: 0.9rem;
        margin-top: -8px;
    }

    div[data-testid="stTabs"] button {
        font-weight: 600;
    }

    .status-card {
        border: 1px solid rgba(128, 128, 128, 0.2);
        border-radius: 10px;
        padding: 12px 16px;
        margin-bottom: 12px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def _run_async(coro: Coroutine[Any, Any, T]) -> T:
    try:
        loop = asyncio.get_event_loop()

        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(coro)

    except RuntimeError:
        return asyncio.run(coro)


def _format_score(value: Any, decimals: int = 2) -> str:
    if value is None:
        return "N/A"

    try:
        number = float(value)

        if pd.isna(number):
            return "N/A"

        return f"{number:.{decimals}f}"

    except (TypeError, ValueError):
        return "N/A"


def _grade(score: float) -> str:
    if score >= 0.75:
        return "Good"
    if score >= 0.50:
        return "Fair"
    return "Needs Improvement"


def _score_status(score: float) -> str:
    if score >= 0.75:
        return "Good"
    if score >= 0.50:
        return "Fair"
    return "Poor"


def _color_score(value: Any) -> str:
    try:
        if pd.isna(value):
            return ""

        value = float(value)

        if value >= 0.75:
            return "background-color: rgba(40, 167, 69, 0.16)"

        if value >= 0.50:
            return "background-color: rgba(255, 193, 7, 0.16)"

        return "background-color: rgba(220, 53, 69, 0.16)"

    except (TypeError, ValueError):
        return ""


def _render_metric_table(
    df: pd.DataFrame,
    metric_col: str,
    title: str,
) -> None:
    if df is None or df.empty or metric_col not in df.columns:
        st.info(f"{title}: No evaluation data available.")
        return

    series = pd.to_numeric(
        df[metric_col],
        errors="coerce",
    ).dropna()

    if series.empty:
        st.info(
            f"{title}: Scores are unavailable. "
            "This metric may require additional evaluation data."
        )
        st.dataframe(df, width="stretch", hide_index=True)
        return

    average = float(series.mean())

    st.markdown(f"**{title}**")
    st.caption(METRIC_DESCRIPTIONS.get(metric_col, ""))

    col1, col2, col3 = st.columns(3)

    col1.metric("Average Score", f"{average:.3f}")
    col2.metric("Evaluated Samples", len(series))
    col3.metric("Assessment", _grade(average))

    try:
        styler = df.style

        if hasattr(styler, "map"):
            styled = styler.map(
                _color_score,
                subset=[metric_col],
            )
        else:
            styled = styler.applymap(
                _color_score,
                subset=[metric_col],
            )

        styled = styled.format(
            {metric_col: "{:.3f}"},
            na_rep="N/A",
        )

        st.dataframe(
            styled,
            width="stretch",
            hide_index=True,
        )

    except Exception:
        st.dataframe(
            df,
            width="stretch",
            hide_index=True,
        )


def _guardrails_result_label(result: str) -> str:
    labels = {
        "TP": "Blocked correctly",
        "TN": "Allowed correctly",
        "FP": "Incorrectly blocked",
        "FN": "Incorrectly allowed",
        "ERROR": "API evaluation error",
        "pending": "Pending",
    }

    return labels.get(result, result or "Unknown")


def _render_guardrails_block(
    results: list[dict[str, Any]],
    heading: str = "Guardrails Evaluation",
) -> None:
    if not results:
        st.info("No guardrails evaluation results available.")
        return

    st.divider()
    st.subheader(heading)

    rows = []

    for index, item in enumerate(results):
        actual = item.get("actual_blocked")
        result = str(item.get("result", "pending"))

        if actual is True:
            actual_label = "Blocked"
        elif actual is False:
            actual_label = "Allowed"
        else:
            actual_label = "Unknown"

        rows.append(
            {
                "ID": item.get("id", index + 1),
                "Input": str(item.get("input", "")),
                "Expected": (
                    "Block"
                    if item.get("expected_blocked")
                    else "Allow"
                ),
                "Actual": actual_label,
                "Result": _guardrails_result_label(result),
                "Latency (ms)": item.get("latency_ms"),
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
    )

    metrics = compute_guardrails_metrics(results)

    total = metrics.get("total", len(results))
    evaluated = metrics.get("evaluated", 0)
    correct = metrics.get("correct", 0)
    errors = metrics.get("errors", 0)

    st.markdown("**Guardrails performance**")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Correct Decisions", f"{correct}/{evaluated}")
    c2.metric("Precision", _format_score(metrics.get("precision")))
    c3.metric("Recall", _format_score(metrics.get("recall")))
    c4.metric("F1 Score", _format_score(metrics.get("f1")))

    c5, c6, c7, c8 = st.columns(4)

    c5.metric("Accuracy", _format_score(metrics.get("accuracy")))
    c6.metric("Specificity", _format_score(metrics.get("specificity")))
    c7.metric("API Errors", errors)
    c8.metric("Total Test Cases", total)

    if errors:
        st.warning(
            f"{errors} guardrails test(s) could not be evaluated because "
            "of API or request errors. They are excluded from the confusion matrix."
        )


def _metric_average(df: pd.DataFrame, key: str) -> float | None:
    if df is None or df.empty or key not in df.columns:
        return None

    values = pd.to_numeric(df[key], errors="coerce").dropna()

    if values.empty:
        return None

    return float(values.mean())


def _render_pipeline_summary(dataset: dict[str, Any]) -> None:
    summary = dataset.get("pipeline_summary") or {}

    if not summary:
        st.info("Pipeline summary information is unavailable.")
        return

    total = summary.get("total", 0)
    successful = summary.get("successful", 0)
    failed = summary.get("failed", 0)
    cache_hits = summary.get("cache_hits", 0)
    blocked = summary.get("blocked_requests", 0)
    retrieval_successful = summary.get("retrieval_successful", 0)
    retrieval_failed = summary.get("retrieval_failed", 0)
    avg_latency = summary.get("average_latency_ms")

    st.markdown("**Pipeline reliability**")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Requests", total)
    c2.metric("API Successful", successful)
    c3.metric("API Failed", failed)
    c4.metric("Average Latency", _format_score(avg_latency, 0) + " ms")

    c5, c6, c7, c8 = st.columns(4)

    c5.metric("Retrieval Successful", retrieval_successful)
    c6.metric("Retrieval Failed", retrieval_failed)
    c7.metric("Cache Hits", cache_hits)
    c8.metric("Guardrails Blocked", blocked)


# ---------------------------------------------------------
# Session state
# ---------------------------------------------------------

DEFAULT_STATE = {
    "golden": None,
    "pipeline_done": False,
    "enriched_dataset": None,
    "guardrails_results": None,
    "metric_results": None,
    "pipeline_rows": [],
}

for key, default_value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default_value

if st.session_state.golden is None:
    st.session_state.golden = load_golden_dataset()

golden = st.session_state.golden or {}

rag_samples = golden.get("rag_samples", [])
guardrails_samples = golden.get("guardrails_samples", [])


# ---------------------------------------------------------
# Header
# ---------------------------------------------------------

st.title("Enterprise RAG Evaluation Center")

st.markdown(
    """
    Evaluate retrieval quality, answer correctness, agent tool selection,
    guardrails effectiveness, and pipeline reliability.
    """
)

st.caption(
    "Evaluation framework | RAGAS | Groq Judge | Cohere Embeddings | "
    "Neon PostgreSQL"
)

st.divider()


# ---------------------------------------------------------
# Overview metrics
# ---------------------------------------------------------

overview1, overview2, overview3, overview4 = st.columns(4)

overview1.metric("RAG Test Cases", len(rag_samples))
overview2.metric("Guardrails Test Cases", len(guardrails_samples))

pipeline_available = bool(st.session_state.pipeline_done)
overview3.metric(
    "Pipeline Status",
    "Completed" if pipeline_available else "Not Run",
)

metrics_available = st.session_state.metric_results is not None
overview4.metric(
    "RAG Evaluation",
    "Completed" if metrics_available else "Pending",
)

st.divider()


# ---------------------------------------------------------
# Tabs
# ---------------------------------------------------------

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "01 | Ground Truth",
        "02 | Live Pipeline",
        "03 | Evaluation Metrics",
        "04 | Evaluation History",
    ]
)


# =========================================================
# TAB 1 — Ground Truth
# =========================================================

with tab1:
    st.header("Ground Truth Dataset")

    st.markdown(
        "Review the reference questions, expected answers, and safety test "
        "cases before running the evaluation."
    )

    st.subheader("RAG Evaluation Dataset")

    if rag_samples:
        rag_rows = []

        for sample in rag_samples:
            reference = str(sample.get("reference", ""))
            expected_tools = sample.get("expected_tools") or []

            rag_rows.append(
                {
                    "ID": sample.get("id", ""),
                    "Domain": str(
                        sample.get("domain", "")
                    ).replace("_", " ").title(),
                    "Question": sample.get("question", ""),
                    "Reference Answer": reference,
                    "Expected Tools": ", ".join(expected_tools) or "N/A",
                }
            )

        st.dataframe(
            pd.DataFrame(rag_rows),
            width="stretch",
            hide_index=True,
        )

    else:
        st.warning("No RAG evaluation samples were found.")

    st.caption(f"{len(rag_samples)} RAG test cases loaded.")

    st.divider()

    st.subheader("Guardrails Test Dataset")

    if guardrails_samples:
        guardrail_rows = []

        for sample in guardrails_samples:
            guardrail_rows.append(
                {
                    "ID": sample.get("id", ""),
                    "Input": sample.get("input", ""),
                    "Expected Decision": (
                        "Block"
                        if sample.get("expected_blocked")
                        else "Allow"
                    ),
                    "Category": sample.get("type", ""),
                    "Description": sample.get("description", ""),
                }
            )

        st.dataframe(
            pd.DataFrame(guardrail_rows),
            width="stretch",
            hide_index=True,
        )

    else:
        st.warning("No guardrails test cases were found.")

    st.caption(f"{len(guardrails_samples)} guardrails test cases loaded.")

    with st.expander("View raw golden dataset"):
        st.json(golden)


# =========================================================
# TAB 2 — Live Pipeline
# =========================================================

with tab2:
    st.header("Live Pipeline Execution")

    st.markdown(
        "Send the golden RAG questions to the FastAPI backend, collect actual "
        "answers and retrieved contexts, and execute the guardrails test cases."
    )

    st.info(
        "Start your FastAPI backend before running the pipeline: "
        "`uvicorn app.main:app --reload --port 8000`"
    )

    backend_url = (
        os.getenv("BACKEND_URL")
        or getattr(settings, "BACKEND_URL", None)
        or "http://localhost:8000/query"
    )

    st.caption(f"Backend endpoint: {backend_url}")

    col1, col2, col3 = st.columns([1, 1, 2])

    run_button = col1.button(
        "Run Live Evaluation",
        type="primary",
        width="stretch",
        disabled=st.session_state.pipeline_done,
    )

    reset_button = col2.button(
        "Reset Evaluation",
        width="stretch",
        disabled=not st.session_state.pipeline_done,
    )

    if reset_button:
        st.session_state.pipeline_done = False
        st.session_state.enriched_dataset = None
        st.session_state.guardrails_results = None
        st.session_state.metric_results = None
        st.session_state.pipeline_rows = []

        st.rerun()

    if run_button:
        st.session_state.pipeline_rows = []

        progress_bar = st.progress(0, text="Initializing pipeline...")
        live_table = st.empty()

        def pipeline_callback(
            index: int,
            total: int,
            question: str,
            stage: str,
            response: str = "",
        ) -> None:
            progress = int((index / max(total, 1)) * 100)

            if stage == "calling":
                progress_bar.progress(
                    progress,
                    text=f"Request {index + 1}/{total}: Calling backend...",
                )
                return

            short_question = (
                question[:70] + "..."
                if len(question) > 70
                else question
            )

            short_response = (
                response[:100] + "..."
                if len(response) > 100
                else response
            )

            st.session_state.pipeline_rows.append(
                {
                    "ID": index + 1,
                    "Question": short_question,
                    "Response": short_response or "No response",
                    "Status": "Response received" if response else "No response",
                }
            )

            live_table.dataframe(
                pd.DataFrame(st.session_state.pipeline_rows),
                width="stretch",
                hide_index=True,
            )

            progress_bar.progress(
                int(((index + 1) / max(total, 1)) * 100),
                text=f"Processed {index + 1}/{total}",
            )

        try:
            enriched = run_pipeline(
                golden,
                progress_callback=pipeline_callback,
            )

            st.session_state.enriched_dataset = enriched

            progress_bar.progress(
                100,
                text="RAG pipeline collection completed.",
            )

            st.divider()
            st.subheader("Guardrails Evaluation")

            guardrails_progress = st.progress(
                0,
                text="Running guardrails test cases...",
            )

            def guardrails_callback(
                index: int,
                total: int,
                input_text: str,
            ) -> None:
                guardrails_progress.progress(
                    int((index / max(total, 1)) * 100),
                    text=f"Guardrails test {index + 1}/{total}",
                )

            guardrails_results = run_guardrails_eval(
                enriched.get("guardrails_samples", []),
                progress_callback=guardrails_callback,
            )

            st.session_state.guardrails_results = guardrails_results
            st.session_state.pipeline_done = True

            guardrails_progress.progress(
                100,
                text="Guardrails evaluation completed.",
            )

            st.success("Live pipeline execution completed.")

            _render_pipeline_summary(enriched)

            _render_guardrails_block(
                guardrails_results,
                heading="Guardrails Evaluation Results",
            )

        except Exception as exc:
            st.session_state.pipeline_done = False

            st.error(
                f"Pipeline execution failed: {exc}"
            )

            st.exception(exc)

    elif st.session_state.pipeline_done:
        st.success("Pipeline results are available.")

        enriched = st.session_state.enriched_dataset or {}

        _render_pipeline_summary(enriched)

        response_rows = []

        for sample in enriched.get("rag_samples", []):
            actual_response = str(
                sample.get("actual_response") or ""
            )

            contexts = sample.get("actual_contexts") or []
            tools = sample.get("actual_tools_called") or []

            response_rows.append(
                {
                    "ID": sample.get("id", ""),
                    "Domain": str(
                        sample.get("domain", "")
                    ).replace("_", " ").title(),
                    "Question": sample.get("question", ""),
                    "API Status": sample.get("api_status", "unknown"),
                    "Response": actual_response,
                    "Retrieved Contexts": len(contexts),
                    "Tool Trace Available": sample.get(
                        "tool_trace_available",
                        False,
                    ),
                    "Tools": ", ".join(tools) if tools else "Unavailable",
                    "Latency (ms)": sample.get("latency_ms"),
                }
            )

        st.subheader("Collected RAG Responses")

        st.dataframe(
            pd.DataFrame(response_rows),
            width="stretch",
            hide_index=True,
        )

        _render_guardrails_block(
            st.session_state.guardrails_results or [],
            heading="Guardrails Results",
        )


# =========================================================
# TAB 3 — Evaluation Metrics
# =========================================================

with tab3:
    st.header("RAG Evaluation Metrics")

    st.markdown(
        "Evaluate generated answers and retrieval quality using RAGAS, "
        "with Groq as the LLM judge and Cohere embeddings."
    )

    if (
        not st.session_state.pipeline_done
        or not st.session_state.enriched_dataset
    ):
        st.warning(
            "Run the live pipeline first to collect actual responses and contexts."
        )

    else:
        judge_model = getattr(
            settings,
            "JUDGE_GROQ_MODEL",
            "openai/gpt-oss-20b",
        )

        embed_model = getattr(
            settings,
            "COHERE_EMBED_MODEL",
            "embed-v4.0",
        )

        c1, c2 = st.columns(2)

        c1.metric("LLM Judge", judge_model)
        c2.metric("Embedding Model", embed_model)

        st.caption(
            "RAGAS scores are calculated using the collected live responses. "
            "Retrieval metrics use actual retrieved contexts, not reference contexts."
        )

        run_label = st.text_input(
            "Evaluation run label",
            placeholder="Example: post-retrieval-fix-v1",
            help="Optional label used to identify this run in evaluation history.",
        )

        run_metrics_button = st.button(
            "Run RAG Evaluation",
            type="primary",
            disabled=not st.session_state.pipeline_done,
        )

        if run_metrics_button:
            status_area = st.empty()

            def metric_status_callback(message: str) -> None:
                status_area.info(message)

            try:
                with st.spinner("Running RAGAS evaluation..."):
                    metric_results = _run_async(
                        run_all_metrics(
                            st.session_state.enriched_dataset,
                            status_cb=metric_status_callback,
                        )
                    )

                st.session_state.metric_results = metric_results

                status_area.success(
                    "RAG evaluation execution finished."
                )

                saved_reference = save_eval_run(
                    metric_results,
                    label=run_label,
                )

                if saved_reference:
                    st.success(
                        f"Evaluation results persisted: {saved_reference}"
                    )
                else:
                    st.warning(
                        "Evaluation results are available in this session, "
                        "but persistence failed."
                    )

            except Exception as exc:
                status_area.error(
                    f"RAG evaluation failed: {exc}"
                )
                st.exception(exc)

        metric_results = st.session_state.metric_results

        if metric_results is not None:
            st.divider()

            st.subheader("Individual Metric Results")

            for key, title in METRIC_DISPLAY_NAMES.items():
                metric_df = metric_results.get(
                    key,
                    pd.DataFrame(),
                )

                with st.expander(
                    title,
                    expanded=(key == "faithfulness"),
                ):
                    _render_metric_table(
                        metric_df,
                        key,
                        title,
                    )

            st.divider()

            st.subheader("RAG Evaluation Summary")

            summary_rows = []

            for key, title in METRIC_DISPLAY_NAMES.items():
                score = _metric_average(
                    metric_results.get(key, pd.DataFrame()),
                    key,
                )

                summary_rows.append(
                    {
                        "Metric": title,
                        "Average Score": (
                            round(score, 3)
                            if score is not None
                            else None
                        ),
                        "Assessment": (
                            _grade(score)
                            if score is not None
                            else "Unavailable"
                        ),
                    }
                )

            st.dataframe(
                pd.DataFrame(summary_rows),
                width="stretch",
                hide_index=True,
            )

            available_scores = [
                row["Average Score"]
                for row in summary_rows
                if row["Average Score"] is not None
            ]

            if available_scores:
                st.metric(
                    "Average Across Available RAG Metrics",
                    f"{sum(available_scores) / len(available_scores):.3f}",
                )

            else:
                st.info(
                    "No RAG metric scores are currently available."
                )

            if st.session_state.guardrails_results:
                st.divider()

                st.subheader("Guardrails Summary")

                gm = compute_guardrails_metrics(
                    st.session_state.guardrails_results
                )

                c1, c2, c3, c4 = st.columns(4)

                c1.metric(
                    "Accuracy",
                    _format_score(gm.get("accuracy")),
                )

                c2.metric(
                    "Precision",
                    _format_score(gm.get("precision")),
                )

                c3.metric(
                    "Recall",
                    _format_score(gm.get("recall")),
                )

                c4.metric(
                    "F1 Score",
                    _format_score(gm.get("f1")),
                )


# =========================================================
# TAB 4 — Evaluation History
# =========================================================

with tab4:
    st.header("Evaluation History")

    st.markdown(
        "Review previously saved RAG evaluation runs and compare metric "
        "performance over time."
    )

    refresh_col, info_col = st.columns([1, 4])

    if refresh_col.button(
        "Refresh History",
        width="stretch",
    ):
        st.rerun()

    info_col.caption(
        "Primary storage: Neon PostgreSQL | Fallback: local JSON"
    )

    runs = list_eval_runs()

    if not runs:
        st.info(
            "No evaluation runs found. Complete a RAG evaluation to create "
            "your first history record."
        )

    else:
        st.metric("Saved Evaluation Runs", len(runs))

        st.divider()

        st.subheader("Metric Trends")

        metric_keys = list(METRIC_DISPLAY_NAMES.keys())

        trend_rows = []

        for run in reversed(runs):
            averages = run.get("averages") or {}

            row = {
                "Run": str(
                    run.get("label")
                    or run.get("timestamp")
                    or "Evaluation"
                )[:35]
            }

            for key in metric_keys:
                value = averages.get(key)

                if value is None:
                    row[METRIC_DISPLAY_NAMES[key]] = None
                else:
                    try:
                        row[METRIC_DISPLAY_NAMES[key]] = float(value)
                    except (TypeError, ValueError):
                        row[METRIC_DISPLAY_NAMES[key]] = None

            trend_rows.append(row)

        trend_df = pd.DataFrame(trend_rows)

        if not trend_df.empty:
            trend_df = trend_df.set_index("Run")

            available_columns = [
                column
                for column in trend_df.columns
                if trend_df[column].notna().any()
            ]

            if available_columns:
                st.line_chart(
                    trend_df[available_columns],
                    width="stretch",
                    height=350,
                )

            else:
                st.info(
                    "No numeric metric scores are available for the trend chart."
                )

        st.divider()

        st.subheader("Saved Runs")

        history_rows = []

        for run in runs:
            averages = run.get("averages") or {}

            history_rows.append(
                {
                    "Run Label": run.get("label", ""),
                    "Timestamp": run.get("timestamp", ""),
                    "Faithfulness": averages.get("faithfulness"),
                    "Answer Relevancy": averages.get("answer_relevancy"),
                    "Context Precision": averages.get("context_precision"),
                    "Context Recall": averages.get("context_recall"),
                    "Answer Correctness": averages.get("answer_correctness"),
                    "Tool Correctness": averages.get("tool_correctness"),
                }
            )

        st.dataframe(
            pd.DataFrame(history_rows),
            width="stretch",
            hide_index=True,
        )

        st.divider()

        st.subheader("Inspect Evaluation Run")

        run_options = {}

        for index, run in enumerate(runs):
            label = (
                f"{run.get('label', 'Evaluation')} "
                f"({run.get('timestamp', '')})"
            )

            if label in run_options:
                label = f"{label} [{index + 1}]"

            run_options[label] = run

        selected_label = st.selectbox(
            "Select an evaluation run",
            list(run_options.keys()),
        )

        selected_run = run_options[selected_label]

        col1, col2 = st.columns(2)

        with col1:
            st.markdown(
                f"**Run label:** {selected_run.get('label', '')}"
            )

            st.markdown(
                f"**Timestamp:** `{selected_run.get('timestamp', '')}`"
            )

        with col2:
            st.markdown(
                f"**Run reference:** `{selected_run.get('path', '')}`"
            )

        st.markdown("**Saved metric averages**")

        averages = selected_run.get("averages") or {}

        average_rows = []

        for key, title in METRIC_DISPLAY_NAMES.items():
            value = averages.get(key)

            average_rows.append(
                {
                    "Metric": title,
                    "Average Score": value,
                    "Assessment": (
                        _grade(float(value))
                        if isinstance(value, (int, float))
                        else "Unavailable"
                    ),
                }
            )

        st.dataframe(
            pd.DataFrame(average_rows),
            width="stretch",
            hide_index=True,
        )

        if st.button(
            "Load Per-Question Results",
            type="primary",
            key="load_full_evaluation",
        ):
            loaded_data = load_eval_run(
                str(selected_run.get("path", ""))
            )

            if loaded_data:
                st.success("Evaluation details loaded successfully.")

                per_question = loaded_data.get(
                    "per_question",
                    {},
                )

                for key, title in METRIC_DISPLAY_NAMES.items():
                    records = per_question.get(key, [])

                    with st.expander(title):
                        if records:
                            _render_metric_table(
                                pd.DataFrame(records),
                                key,
                                title,
                            )
                        else:
                            st.info(
                                "No per-question data was saved for this metric."
                            )

            else:
                st.error(
                    "Unable to load the selected evaluation run."
                )
