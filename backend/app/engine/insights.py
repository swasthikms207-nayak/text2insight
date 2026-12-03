import json
import re
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional, Tuple
from ..models import ChartSpec, InsightReport
from .executor import clean_for_json
from .generator import call_llm_json

def _is_datetime_series(series: pd.Series, col_name: Any) -> bool:
    """Returns True if a column represents date/time values."""
    if pd.api.types.is_datetime64_any_dtype(series) or isinstance(series.dtype, pd.PeriodDtype):
        return True
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return False

    name_lower = str(col_name).lower()
    has_date_name = any(k in name_lower for k in ("date", "time", "month", "year", "quarter", "day", "week"))
    non_null = series.dropna()
    if non_null.empty:
        return has_date_name

    if has_date_name:
        return True

    sample = non_null.astype(str).str.strip().head(10)
    time_pattern = re.compile(
        r"^(\d{4}|\d{4}-\d{2}|\d{4}-\d{2}-\d{2}|\d{4}-Q[1-4]|Q[1-4]\s+\d{4}|[A-Za-z]+\s+\d{4}|\d{1,2}\s+[A-Za-z]+\s+\d{4})$",
        re.IGNORECASE,
    )
    if bool(sample.apply(lambda v: bool(time_pattern.match(v))).all()):
        return True

    try:
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        return bool(parsed.notna().all())
    except Exception:
        return False


def _is_numeric_series(series: pd.Series) -> bool:
    return bool(pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series))


def _is_id_column(series: pd.Series, col_name: Any, other_numeric_exists: bool = False) -> bool:
    """Returns True for ID-like columns (name ends with 'id' or unique integer identifiers)."""
    name_lower = str(col_name).strip().lower()
    if name_lower == "id" or name_lower.endswith("_id") or name_lower.endswith("id"):
        return True
    if pd.api.types.is_integer_dtype(series):
        non_null = series.dropna()
        if len(non_null) >= 2 and non_null.is_unique:
            # Sequential 0..n-1 / 1..n or large unique integer column, or another metric column exists
            vals = set(int(v) for v in non_null)
            is_seq = vals == set(range(1, len(non_null) + 1)) or vals == set(range(0, len(non_null)))
            if is_seq or other_numeric_exists or len(non_null) > 10:
                return True
    return False


def choose_columns(df: pd.DataFrame) -> Dict[str, Any]:
    """Selects x-axis (first date col, else first category/text col) and y-axis numeric candidates excluding IDs."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return {"x": None, "y": None, "x_candidates": [], "y_candidates": []}

    date_cols = []
    cat_cols = []
    raw_num_cols = []

    for c in df.columns:
        if _is_numeric_series(df[c]):
            raw_num_cols.append(c)
        elif _is_datetime_series(df[c], c):
            date_cols.append(c)
        elif not pd.api.types.is_bool_dtype(df[c]):
            cat_cols.append(c)

    non_id_named = [
        c for c in raw_num_cols
        if not (str(c).strip().lower() == "id" or str(c).strip().lower().endswith("id"))
    ]
    y_candidates = [
        c for c in raw_num_cols
        if not _is_id_column(df[c], c, other_numeric_exists=len(non_id_named) > 1)
    ]

    x_candidates = date_cols + cat_cols
    x = x_candidates[0] if x_candidates else None
    y = y_candidates[0] if y_candidates else None

    return {
        "x": x,
        "y": y,
        "x_candidates": x_candidates,
        "y_candidates": y_candidates,
    }


def choose_chart(
    df: pd.DataFrame,
    requested: Optional[str] = None,
    x: Optional[str] = None,
    y: Optional[str] = None,
) -> str:
    """Selects 'none', 'bar', 'line', or 'pie' using fixed deterministic rules."""
    if df is None:
        return "none"
    if isinstance(df, pd.Series):
        df = df.to_frame()
    if not isinstance(df, pd.DataFrame) or df.empty:
        return "none"

    n_rows, n_cols = df.shape
    if n_rows < 2 or n_cols < 2 or n_rows > 50:
        return "none"

    cols_info = choose_columns(df)
    if y is not None:
        if y not in df.columns or not _is_numeric_series(df[y]):
            return "none"
        y_candidates = [y]
    else:
        y_candidates = cols_info["y_candidates"]

    if not y_candidates:
        return "none"

    if x is not None:
        if x not in df.columns:
            return "none"
        x_col = x
    else:
        x_col = cols_info["x"] if cols_info["x"] is not None else df.columns[0]

    req = requested.strip().lower() if isinstance(requested, str) else None

    if req == "pie" and n_rows <= 8 and len(y_candidates) == 1:
        vals = pd.to_numeric(df[y_candidates[0]], errors="coerce").dropna()
        if not vals.empty and bool((vals >= 0).all()):
            return "pie"

    if _is_datetime_series(df[x_col], x_col):
        return "line"

    return "bar"


def _infer_requested_chart(question: str) -> Optional[str]:
    q = (question or "").lower()
    if any(k in q for k in ("pie", "share", "proportion", "percentage", "breakdown")):
        return "pie"
    if any(k in q for k in ("line", "trend", "over time", "timeline")):
        return "line"
    return None


def _build_chart_spec(
    df: pd.DataFrame,
    question: str,
    chart_type: str,
    x_key: str,
    y_keys: List[str],
) -> ChartSpec:
    if chart_type == "none" or not x_key or not y_keys:
        return ChartSpec(recommended=False, chart_type="none", title="No Chart", data=[])

    chart_df = df.head(50).copy()
    chart_data = [
        {str(k): clean_for_json(v) for k, v in row.items()}
        for _, row in chart_df.iterrows()
    ]
    labels = {str(k): str(k).replace("_", " ").title() for k in ([x_key] + y_keys) if k}
    title = question.strip().rstrip("?").capitalize() or "Data Visualization"

    return ChartSpec(
        recommended=True,
        chart_type=chart_type,
        title=title,
        x_key=str(x_key),
        y_keys=[str(y) for y in y_keys],
        labels=labels,
        data=chart_data,
        description=f"{chart_type.capitalize()} chart comparing {', '.join(labels.get(str(y), str(y)) for y in y_keys)} across {labels.get(str(x_key), str(x_key))}.",
    )


def validate_llm_chart_choice(
    df: pd.DataFrame,
    llm_res: Optional[Dict[str, Any]],
    fallback_x: Optional[str],
    fallback_y: Optional[str],
    fallback_chart: str,
) -> Tuple[Optional[str], Optional[str], str, Optional[str]]:
    """Validates LLM JSON {x, y, chart, insight}; falls back to rule-based choice on any failure."""
    if not isinstance(llm_res, dict):
        return fallback_x, fallback_y, fallback_chart, None

    llm_x = llm_res.get("x")
    llm_y = llm_res.get("y")
    llm_chart = llm_res.get("chart")
    llm_insight = llm_res.get("insight")

    insight_text = llm_insight.strip() if isinstance(llm_insight, str) and llm_insight.strip() else None

    if (
        not isinstance(llm_x, str)
        or not isinstance(llm_y, str)
        or not isinstance(llm_chart, str)
        or llm_x not in df.columns
        or llm_y not in df.columns
        or not _is_numeric_series(df[llm_y])
        or llm_x == llm_y
    ):
        return fallback_x, fallback_y, fallback_chart, insight_text

    req_chart = llm_chart.strip().lower()
    if req_chart not in ("bar", "line", "pie"):
        return fallback_x, fallback_y, fallback_chart, insight_text

    checked_chart = choose_chart(df, requested=req_chart, x=llm_x, y=llm_y)
    if checked_chart != req_chart:
        return fallback_x, fallback_y, fallback_chart, insight_text

    return llm_x, llm_y, checked_chart, insight_text


def generate_chart_spec(df: pd.DataFrame, question: str) -> ChartSpec:
    """Intelligently detects the best chart configuration based on result shape and types."""
    if df is None:
        return ChartSpec(recommended=False, chart_type="none", title="No Chart", data=[])

    if isinstance(df, pd.Series):
        df = df.to_frame()
    if not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()

    cols_info = choose_columns(df)
    x_key = cols_info["x"]
    y_candidates = cols_info["y_candidates"]
    requested = _infer_requested_chart(question)
    chart_type = choose_chart(df, requested=requested, x=x_key, y=y_candidates[0] if y_candidates else None)

    if chart_type == "none" or not x_key or not y_candidates:
        return ChartSpec(recommended=False, chart_type="none", title="No Chart", data=[])

    y_keys = [y_candidates[0]] if chart_type == "pie" else y_candidates[:3]
    return _build_chart_spec(df, question, chart_type, str(x_key), [str(y) for y in y_keys])


def generate_chart_and_insights(
    df: pd.DataFrame,
    question: str,
    provider: str = "groq",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Tuple[ChartSpec, InsightReport]:
    """Selects columns & chart type (using 1 combined LLM call only when multiple numeric candidates exist)."""
    insight = generate_insights(df, question)

    if df is None:
        return ChartSpec(recommended=False, chart_type="none", title="No Chart", data=[]), insight

    if isinstance(df, pd.Series):
        df = df.to_frame()
    if not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()

    cols_info = choose_columns(df)
    rule_x = cols_info["x"]
    y_candidates = cols_info["y_candidates"]
    rule_y = y_candidates[0] if y_candidates else None
    requested = _infer_requested_chart(question)
    rule_chart = choose_chart(df, requested=requested, x=rule_x, y=rule_y)

    if rule_chart == "none" or not rule_x or not rule_y:
        return ChartSpec(recommended=False, chart_type="none", title="No Chart", data=[]), insight

    # Exactly one x and one y candidate -> no LLM call
    if len(cols_info["x_candidates"]) <= 1 and len(y_candidates) <= 1:
        return _build_chart_spec(df, question, rule_chart, str(rule_x), [str(rule_y)]), insight

    # Multiple numeric candidates -> ONE small combined LLM call (schema + 3 sample rows)
    chosen_x, chosen_y, chosen_chart = str(rule_x), str(rule_y), rule_chart
    if len(y_candidates) > 1:
        dtypes_map = {str(c): str(df[c].dtype) for c in df.columns}
        sample_rows = [
            {str(k): clean_for_json(v) for k, v in row.items()}
            for _, row in df.head(3).iterrows()
        ]
        prompt = (
            "Choose the best chart axes, chart type, and a 1-2 sentence insight for this query result.\n"
            f"Question: {question}\n"
            f"Columns & dtypes: {json.dumps(dtypes_map)}\n"
            f"Sample rows (3): {json.dumps(sample_rows)}\n"
            'Return strict JSON only: {"x": "<col>", "y": "<numeric_col>", "chart": "bar|line|pie", "insight": "<summary>"}'
        )
        llm_res = call_llm_json(
            prompt=prompt,
            provider=provider,
            api_key=api_key,
            model_name=model_name,
            base_url=base_url,
        )
        v_x, v_y, v_chart, llm_insight = validate_llm_chart_choice(
            df, llm_res, str(rule_x), str(rule_y), rule_chart
        )
        chosen_x, chosen_y, chosen_chart = str(v_x), str(v_y), v_chart
        if llm_insight:
            insight.summary = llm_insight

    y_keys = [chosen_y] if chosen_chart == "pie" else [chosen_y] + [str(c) for c in y_candidates if str(c) != chosen_y][:2]
    return _build_chart_spec(df, question, chosen_chart, chosen_x, y_keys), insight


def generate_insights(df: pd.DataFrame, question: str) -> InsightReport:
    """Generates structured short insights and high-level analytical highlights."""
    if df is None or df.empty:
        return InsightReport(
            headline="No records found",
            summary="The executed query returned zero matching rows. Check filter conditions or dataset parameters.",
            key_metrics=[],
            takeaways=["Verify that column names match the schema.", "Consider relaxing filter conditions."]
        )

    # Convert Series to DataFrame
    if isinstance(df, pd.Series):
        df = df.to_frame()
    if not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()

    total_rows = len(df)
    cols = list(df.columns)
    num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in cols if not pd.api.types.is_numeric_dtype(df[c])]

    key_metrics = []
    takeaways = []

    # If single row / aggregate result
    if total_rows == 1:
        row = df.iloc[0]
        headline_parts = []
        for col in cols[:3]:
            val = row[col]
            if isinstance(val, (int, float, np.number)):
                val_str = f"{val:,.2f}" if isinstance(val, float) else f"{val:,}"
            else:
                val_str = str(val)
            key_metrics.append({
                "label": col.replace("_", " ").title(),
                "value": val_str,
                "badge": "Calculated Metric"
            })
            headline_parts.append(f"{col.replace('_', ' ').title()}: {val_str}")
        
        headline = " | ".join(headline_parts)
        summary = f"Summary calculation completed across the dataset answering '{question}'."
        takeaways = [
            f"The computed figure reflects the active filter and aggregation parameters.",
            f"Result based on 1 aggregated row returned."
        ]
        return InsightReport(headline=headline, summary=summary, key_metrics=key_metrics, takeaways=takeaways)

    # Multi-row result: analyze top values, averages, and distribution
    if num_cols:
        primary_metric = num_cols[0]
        total_val = df[primary_metric].sum()
        mean_val = df[primary_metric].mean()
        max_idx = df[primary_metric].idxmax()
        min_idx = df[primary_metric].idxmin()
        max_val = df.loc[max_idx, primary_metric]
        min_val = df.loc[min_idx, primary_metric]

        name_col = cat_cols[0] if cat_cols else None
        top_name = str(df.loc[max_idx, name_col]) if name_col else f"Row #{max_idx + 1}"
        low_name = str(df.loc[min_idx, name_col]) if name_col else f"Row #{min_idx + 1}"

        # Format numbers
        fmt_total = f"{total_val:,.2f}" if isinstance(total_val, float) else f"{total_val:,}"
        fmt_avg = f"{mean_val:,.2f}"
        fmt_max = f"{max_val:,.2f}" if isinstance(max_val, float) else f"{max_val:,}"

        metric_label = primary_metric.replace("_", " ").title()

        key_metrics.append({
            "label": f"Top Performer ({metric_label})",
            "value": f"{top_name} ({fmt_max})",
            "badge": "Leader"
        })
        key_metrics.append({
            "label": f"Average {metric_label}",
            "value": fmt_avg,
            "badge": "Mean"
        })
        key_metrics.append({
            "label": f"Total {metric_label}",
            "value": fmt_total,
            "badge": f"{total_rows} entries"
        })

        pct_top = round((max_val / total_val * 100), 1) if total_val else 0
        headline = f"{top_name} leads with {fmt_max} ({pct_top}% of total {metric_label})"
        summary = (
            f"Analysis of {total_rows} records shows a significant variance in {metric_label}. "
            f"The highest value was recorded by {top_name} ({fmt_max}), while {low_name} recorded the lowest ({min_val})."
        )
        takeaways.append(f"{top_name} represents the primary contributor for {metric_label}.")
        takeaways.append(f"Average {metric_label} stands at {fmt_avg} across all {total_rows} evaluated items.")
        if total_rows > 3:
            top_3_sum = df.nlargest(3, primary_metric)[primary_metric].sum()
            top_3_pct = round((top_3_sum / total_val * 100), 1) if total_val else 0
            takeaways.append(f"Top 3 entries account for {top_3_pct}% of cumulative {metric_label}.")
    else:
        # Categorical only
        headline = f"Identified {total_rows} matching categories"
        summary = f"Query executed successfully returning {total_rows} unique records."
        key_metrics.append({
            "label": "Total Categories",
            "value": str(total_rows),
            "badge": "Distinct"
        })
        takeaways.append(f"Retrieved {len(cols)} distinct dimensions.")

    return InsightReport(
        headline=headline,
        summary=summary,
        key_metrics=key_metrics,
        takeaways=takeaways
    )
