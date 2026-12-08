import logging
import time
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from ..models import QueryRequest, QueryResponse, CustomCodeRequest, SafetyResult
from .datasets import DATASETS_CACHE, MULTI_DATASETS_CACHE, METADATA_CACHE, POSTGRES_CONFIGS
from ..engine.generator import generate_code_and_reasoning, retry_code_with_error
from ..engine.safety import validate_sql_safety, validate_pandas_safety, validate_user_prompt
from ..engine.executor import (
    execute_sql_duckdb,
    execute_sql_postgres,
    execute_pandas_safe,
    df_to_json_result,
    clean_result_df,
)
from ..engine.insights import generate_chart_spec, generate_insights, generate_chart_and_insights
from ..engine.pdf_report import generate_analysis_pdf

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/query", tags=["query"])

def _is_retryable_execution_error(err_msg: str) -> bool:
    """Returns True for unknown column, unknown table, or type/cast execution errors."""
    low = (err_msg or "").lower()
    retry_markers = (
        "binder error",
        "catalog error",
        "conversion error",
        "referenced column",
        "not found in from clause",
        "does not have a column",
        "table with name",
        "does not exist",
        "no such column",
        "no such table",
        "unknown column",
        "cannot find column",
        "could not convert",
        "cannot compare",
        "invalid input syntax",
        "keyerror",
        "nameerror",
        "typeerror",
        "valueerror",
        "cast",
        "mismatch",
    )
    return any(marker in low for marker in retry_markers)


def _validate_and_execute(code: str, code_type: str, df, meta, dataset_id: str, extra_tables):
    """Runs safety validation and 5-second timeout execution for SQL or Pandas code."""
    if code_type == "sql":
        safety_status = validate_sql_safety(code)
    else:
        safety_status = validate_pandas_safety(code)

    if not safety_status.passed:
        return safety_status, None, None

    if code_type == "sql":
        if meta.source_type == "postgres" and dataset_id in POSTGRES_CONFIGS:
            pg_config = POSTGRES_CONFIGS[dataset_id]
            res_df, exec_time = execute_sql_postgres(safety_status.sanitized_code, pg_config)
        else:
            res_df, exec_time = execute_sql_duckdb(
                safety_status.sanitized_code, df, extra_tables=extra_tables
            )
    else:
        res_df, exec_time = execute_pandas_safe(
            safety_status.sanitized_code, df, extra_tables=extra_tables
        )
    return safety_status, res_df, exec_time


@router.post("/execute", response_model=QueryResponse, response_model_exclude_none=True)
def execute_natural_language_query(req: QueryRequest):
    """Translates a natural language question into SQL or Pandas, validates safety, executes, and returns table, chart, and insights."""
    if req.dataset_id not in DATASETS_CACHE:
        raise HTTPException(status_code=404, detail=f"Dataset with ID '{req.dataset_id}' not found.")

    df = DATASETS_CACHE[req.dataset_id]
    meta = METADATA_CACHE[req.dataset_id]
    extra_tables = MULTI_DATASETS_CACHE.get(req.dataset_id)

    # Rule Validation: Detect invalid user prompts before sending to LLM
    validation_df = df
    if extra_tables:
        import pandas as pd
        all_cols = {}
        for tdf in extra_tables.values():
            for c in tdf.columns:
                if c not in all_cols:
                    all_cols[c] = pd.Series(dtype=tdf[c].dtype)
        validation_df = pd.DataFrame(all_cols)
    prompt_check = validate_user_prompt(req.question, validation_df)
    if not prompt_check.is_valid:
        error_msg = prompt_check.clarification if prompt_check.clarification else prompt_check.message
        return QueryResponse(
            success=False,
            question=req.question,
            code="",
            code_type="sql" if req.mode != "pandas" else "pandas",
            reasoning=f"Prompt rejected ({prompt_check.rule_violated}): {prompt_check.message}",
            columns=[],
            rows=[],
            total_rows=0,
            execution_time_ms=0.0,
            safety=SafetyResult(
                passed=False,
                message=prompt_check.message,
                sanitized_code="",
                rules_applied=[f"Rule: {prompt_check.rule_violated}"],
                risk_level="medium" if prompt_check.clarification else "blocked"
            ),
            chart=generate_chart_spec(None, req.question),
            insight=generate_insights(None, req.question),
            error=error_msg
        )

    # Use sanitized prompt for generation
    sanitized_question = prompt_check.sanitized_prompt

    # Generate Code using chosen provider / smart fallback
    try:
        code, code_type, reasoning = generate_code_and_reasoning(
            question=sanitized_question,
            df=df,
            mode=req.mode,
            provider=req.provider,
            api_key=req.api_key,
            model_name=req.model_name,
            base_url=req.base_url,
            extra_tables=extra_tables,
            is_postgres=(meta.source_type == "postgres"),
        )
    except Exception as e:
        return QueryResponse(
            success=False,
            question=req.question,
            code="",
            code_type="sql",
            reasoning=f"Generation failed with {req.provider}: {str(e)}",
            columns=[],
            rows=[],
            total_rows=0,
            execution_time_ms=0.0,
            safety=SafetyResult(
                passed=False,
                message=str(e),
                sanitized_code="",
                rules_applied=["LLM Provider Required"],
                risk_level="blocked"
            ),
            chart=generate_chart_spec(None, req.question),
            insight=generate_insights(None, req.question),
            error=str(e)
        )

    if code_type == "none":
        friendly_msg = reasoning or "The loaded dataset does not contain the data needed to answer this question."
        return QueryResponse(
            success=False,
            question=req.question,
            code="",
            code_type="none",
            reasoning=friendly_msg,
            columns=[],
            rows=[],
            total_rows=0,
            execution_time_ms=0.0,
            safety=SafetyResult(
                passed=True,
                message=friendly_msg,
                sanitized_code="",
                rules_applied=["Schema Feasibility Check"],
                risk_level="low"
            ),
            chart_type="none",
            chart=generate_chart_spec(None, req.question),
            insight=generate_insights(None, req.question),
            error=friendly_msg
        )

    # Safety validation + Safe execution (with at most 1 retry on column/table/cast errors)
    safety_status = None
    res_df = None
    exec_time = 0.0
    try:
        safety_status, res_df, exec_time = _validate_and_execute(
            code, code_type, df, meta, req.dataset_id, extra_tables
        )
        if not safety_status.passed:
            return QueryResponse(
                success=False,
                question=req.question,
                code=code,
                code_type=code_type,
                reasoning=reasoning,
                columns=[],
                rows=[],
                total_rows=0,
                execution_time_ms=0.0,
                safety=safety_status,
                chart=generate_chart_spec(None, req.question),
                insight=generate_insights(None, req.question),
                error=f"Safety verification rejected the query: {safety_status.message}"
            )
    except Exception as e:
        first_err = str(e)
        if _is_retryable_execution_error(first_err):
            try:
                code, code_type, reasoning = retry_code_with_error(
                    question=sanitized_question,
                    failed_code=safety_status.sanitized_code if safety_status else code,
                    error_message=first_err,
                    df=df,
                    mode=req.mode,
                    provider=req.provider,
                    api_key=req.api_key,
                    model_name=req.model_name,
                    base_url=req.base_url,
                    extra_tables=extra_tables,
                    is_postgres=(meta.source_type == "postgres"),
                )
                if code_type == "none":
                    friendly_msg = reasoning or "The loaded dataset does not contain the data needed to answer this question."
                    return QueryResponse(
                        success=False,
                        question=req.question,
                        code="",
                        code_type="none",
                        reasoning=friendly_msg,
                        columns=[],
                        rows=[],
                        total_rows=0,
                        execution_time_ms=0.0,
                        safety=SafetyResult(
                            passed=True,
                            message=friendly_msg,
                            sanitized_code="",
                            rules_applied=["Schema Feasibility Check"],
                            risk_level="low"
                        ),
                        chart_type="none",
                        chart=generate_chart_spec(None, req.question),
                        insight=generate_insights(None, req.question),
                        error=friendly_msg
                    )
                safety_status, res_df, exec_time = _validate_and_execute(
                    code, code_type, df, meta, req.dataset_id, extra_tables
                )
                if not safety_status.passed:
                    return QueryResponse(
                        success=False,
                        question=req.question,
                        code=code,
                        code_type=code_type,
                        reasoning=reasoning,
                        columns=[],
                        rows=[],
                        total_rows=0,
                        execution_time_ms=0.0,
                        safety=safety_status,
                        chart=generate_chart_spec(None, req.question),
                        insight=generate_insights(None, req.question),
                        error=f"Safety verification rejected the query: {safety_status.message}"
                    )
            except Exception as retry_err:
                logger.error(
                    "Query retry failed for question %r: %s (initial error: %s)",
                    req.question,
                    retry_err,
                    first_err,
                    exc_info=True,
                )
                friendly_retry_msg = "I couldn't match your question to this data. Try rephrasing, for example by mentioning what you want to measure."
                return QueryResponse(
                    success=False,
                    question=req.question,
                    code=safety_status.sanitized_code if safety_status else code,
                    code_type=code_type,
                    reasoning=friendly_retry_msg,
                    columns=[],
                    rows=[],
                    total_rows=0,
                    execution_time_ms=0.0,
                    safety=safety_status,
                    chart=generate_chart_spec(None, req.question),
                    insight=generate_insights(None, req.question),
                    error=friendly_retry_msg
                )
        else:
            return QueryResponse(
                success=False,
                question=req.question,
                code=safety_status.sanitized_code if safety_status else code,
                code_type=code_type,
                reasoning=reasoning,
                columns=[],
                rows=[],
                total_rows=0,
                execution_time_ms=0.0,
                safety=safety_status,
                chart=generate_chart_spec(None, req.question),
                insight=generate_insights(None, req.question),
                error=f"Execution error: {first_err}"
            )

    # Clean result DataFrame (datetime formatting & float rounding) before table/chart/insight/export
    res_df = clean_result_df(res_df)

    # Convert results
    columns, rows, total_rows = df_to_json_result(res_df)

    # Enrich rows with full dataset columns when query is row-level so toggling any column displays data
    try:
        if df is not None and not df.empty and rows:
            common_cols = [c for c in res_df.columns if c in df.columns]
            if common_cols and len(res_df.columns) < len(df.columns) and len(res_df) <= len(df):
                from ..engine.executor import clean_for_json
                key_col = next((c for c in common_cols if df[c].is_unique and res_df[c].is_unique), None)
                if not key_col and len(common_cols) >= 1:
                    key_col = common_cols[0]
                if key_col:
                    remaining_cols = [c for c in df.columns if c not in res_df.columns]
                    lookup = df.set_index(key_col)[remaining_cols].to_dict(orient="index")
                    for r in rows:
                        k = r.get(key_col)
                        if k in lookup:
                            for extra_col, extra_val in lookup[k].items():
                                if extra_col not in r:
                                    r[extra_col] = clean_for_json(extra_val)
    except Exception:
        pass

    chart_spec, insights = generate_chart_and_insights(
        res_df,
        req.question,
        provider=req.provider,
        api_key=req.api_key,
        model_name=req.model_name,
        base_url=req.base_url,
    )

    return QueryResponse(
        success=True,
        question=req.question,
        code=safety_status.sanitized_code,
        code_type=code_type,
        reasoning=reasoning,
        columns=columns,
        rows=rows,
        total_rows=total_rows,
        execution_time_ms=exec_time,
        safety=safety_status,
        chart_type=chart_spec.chart_type,
        chart_data=None if chart_spec.chart_type == "none" else chart_spec.data,
        chart=chart_spec,
        insight=insights,
        error=None
    )


@router.post("/validate-prompt")
def validate_prompt_only(req: QueryRequest):
    """Explicitly checks all 10 prompt and safety rules before running any query."""
    df = DATASETS_CACHE.get(req.dataset_id)
    check = validate_user_prompt(req.question, df)
    return {
        "is_valid": check.is_valid,
        "rule_violated": check.rule_violated,
        "message": check.message,
        "clarification": check.clarification,
        "sanitized_prompt": check.sanitized_prompt
    }


@router.post("/run-custom", response_model=QueryResponse, response_model_exclude_none=True)
def run_custom_user_code(req: CustomCodeRequest):
    """Executes user-edited SQL or Pandas code with the same AST and sandbox safety constraints."""
    if req.dataset_id not in DATASETS_CACHE:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    df = DATASETS_CACHE[req.dataset_id]
    meta = METADATA_CACHE[req.dataset_id]
    extra_tables = MULTI_DATASETS_CACHE.get(req.dataset_id)
    question = req.original_question or "Custom Code Query"

    # Validate code
    if req.code_type == "sql":
        safety_status = validate_sql_safety(req.code)
    else:
        safety_status = validate_pandas_safety(req.code)

    if not safety_status.passed:
        return QueryResponse(
            success=False,
            question=question,
            code=req.code,
            code_type=req.code_type,
            reasoning="Custom query submitted by user.",
            columns=[],
            rows=[],
            total_rows=0,
            execution_time_ms=0.0,
            safety=safety_status,
            chart=generate_chart_spec(None, question),
            insight=generate_insights(None, question),
            error=f"Code rejected: {safety_status.message}"
        )

    # Safe execution
    try:
        if req.code_type == "sql":
            if meta.source_type == "postgres" and req.dataset_id in POSTGRES_CONFIGS:
                pg_config = POSTGRES_CONFIGS[req.dataset_id]
                res_df, exec_time = execute_sql_postgres(safety_status.sanitized_code, pg_config)
            else:
                res_df, exec_time = execute_sql_duckdb(
                    safety_status.sanitized_code, df, extra_tables=extra_tables
                )
        else:
            res_df, exec_time = execute_pandas_safe(
                safety_status.sanitized_code, df, extra_tables=extra_tables
            )

    except Exception as e:
        return QueryResponse(
            success=False,
            question=question,
            code=safety_status.sanitized_code,
            code_type=req.code_type,
            reasoning="Custom query submitted by user.",
            columns=[],
            rows=[],
            total_rows=0,
            execution_time_ms=0.0,
            safety=safety_status,
            chart=generate_chart_spec(None, question),
            insight=generate_insights(None, question),
            error=f"Execution error: {str(e)}"
        )

    res_df = clean_result_df(res_df)
    columns, rows, total_rows = df_to_json_result(res_df)
    chart_spec = generate_chart_spec(res_df, question)
    insights = generate_insights(res_df, question)

    return QueryResponse(
        success=True,
        question=question,
        code=safety_status.sanitized_code,
        code_type=req.code_type,
        reasoning="Successfully executed user-customized query.",
        columns=columns,
        rows=rows,
        total_rows=total_rows,
        execution_time_ms=exec_time,
        safety=safety_status,
        chart_type=chart_spec.chart_type,
        chart_data=None if chart_spec.chart_type == "none" else chart_spec.data,
        chart=chart_spec,
        insight=insights,
        error=None
    )


class ExportPdfRequest(BaseModel):
    dataset_name: str = ""
    row_count: Optional[int] = None
    question: str = ""
    insight: Optional[Dict[str, Any]] = None
    columns: Optional[List[Dict[str, Any]]] = None
    rows: Optional[List[Dict[str, Any]]] = None
    total_rows: Optional[int] = None
    code: str = ""
    code_type: str = ""
    chart_type: str = "none"
    chart_image: Optional[str] = None
    chart_width: int = 0
    chart_height: int = 0


@router.post("/export-pdf")
def export_analysis_pdf(req: ExportPdfRequest):
    """Generates and returns an immediate downloadable PDF analysis report."""
    pdf_bytes = generate_analysis_pdf(
        dataset_name=req.dataset_name,
        row_count=req.row_count,
        question=req.question,
        insight=req.insight,
        columns=req.columns,
        rows=req.rows,
        total_rows=req.total_rows,
        code=req.code,
        code_type=req.code_type,
        chart_type=req.chart_type,
        chart_image=req.chart_image,
        chart_width=req.chart_width,
        chart_height=req.chart_height,
    )
    filename = f"text2insight_report_{int(time.time())}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
