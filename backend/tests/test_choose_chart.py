import sys
from pathlib import Path
import pandas as pd

# Ensure backend package is importable when running pytest from repo root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engine.insights import (
    choose_chart,
    choose_columns,
    generate_chart_spec,
    validate_llm_chart_choice,
)
from app.engine.pdf_report import generate_analysis_pdf


def test_single_value_result_returns_none():
    df = pd.DataFrame({"total_revenue": [42000]})
    assert choose_chart(df) == "none"


def test_empty_result_returns_none():
    df = pd.DataFrame({"category": pd.Series(dtype="str"), "amount": pd.Series(dtype="float")})
    assert choose_chart(df) == "none"


def test_text_only_result_returns_none():
    df = pd.DataFrame({
        "customer": ["Alice", "Bob", "Charlie"],
        "region": ["North", "South", "East"],
    })
    assert choose_chart(df) == "none"


def test_over_50_rows_returns_none():
    df = pd.DataFrame({
        "item": [f"Item {i}" for i in range(100)],
        "sales": list(range(100)),
    })
    assert choose_chart(df) == "none"


def test_date_plus_number_returns_line():
    df = pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=6, freq="MS"),
        "revenue": [100, 120, 130, 125, 150, 175],
    })
    assert choose_chart(df) == "line"
    assert choose_chart(df, requested="line") == "line"


def test_five_categories_plus_number_returns_bar():
    df = pd.DataFrame({
        "category": ["SaaS", "Retail", "Finance", "Health", "Media"],
        "revenue": [500, 420, 380, 290, 210],
    })
    assert choose_chart(df) == "bar"


def test_negative_values_with_pie_request_not_pie():
    df = pd.DataFrame({
        "category": ["A", "B", "C", "D"],
        "profit": [120, -45, 80, 30],
    })
    assert choose_chart(df, requested="pie") == "bar"


def test_valid_pie_request():
    df = pd.DataFrame({
        "category": ["A", "B", "C", "D", "E"],
        "share": [30, 25, 20, 15, 10],
    })
    assert choose_chart(df, requested="pie") == "pie"


def test_generate_chart_spec_omits_data_when_none():
    df = pd.DataFrame({"total": [999]})
    spec = generate_chart_spec(df, "What is the total?")
    assert spec.chart_type == "none"
    assert spec.data == []
    assert spec.recommended is False


def test_pdf_report_skips_chart_section_when_none():
    pdf_bytes = generate_analysis_pdf(
        dataset_name="test.csv",
        row_count=1,
        question="What is total?",
        insight={"headline": "Total is 999", "summary": "Single metric."},
        columns=[{"name": "total", "type": "INTEGER"}],
        rows=[{"total": 999}],
        total_rows=1,
        code="SELECT SUM(x) AS total FROM data",
        code_type="sql",
        chart_type="none",
        chart_image=None,
        chart_width=0,
        chart_height=0,
    )
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"VISUALIZATION" not in pdf_bytes


def test_choose_columns_excludes_id_and_prefers_date_x():
    df = pd.DataFrame({
        "user_id": [1, 2, 3, 4],
        "region": ["North", "South", "East", "West"],
        "order_date": pd.date_range("2025-01-01", periods=4, freq="D"),
        "revenue": [100.0, 200.0, 150.0, 300.0],
    })
    cols = choose_columns(df)
    assert cols["x"] == "order_date"
    assert cols["y_candidates"] == ["revenue"]
    assert choose_chart(df, x=cols["x"], y=cols["y"]) == "line"


def test_choose_chart_uses_explicit_x_and_y():
    df = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "notes": ["a", "b", "c", "d"],
        "created_date": pd.date_range("2025-01-01", periods=4, freq="D"),
        "profit": [10, 20, 30, 40],
    })
    assert choose_chart(df, x="created_date", y="profit") == "line"
    assert choose_chart(df, x="notes", y="profit") == "bar"


def test_validate_llm_chart_choice_falls_back_on_invalid_or_negative_pie():
    df = pd.DataFrame({
        "category": ["A", "B", "C", "D"],
        "revenue": [100, 200, 300, 400],
        "profit": [50, -20, 80, 90],
    })
    # Invalid column -> fallback
    x, y, chart, _ = validate_llm_chart_choice(
        df, {"x": "missing", "y": "revenue", "chart": "bar"}, "category", "revenue", "bar"
    )
    assert (x, y, chart) == ("category", "revenue", "bar")

    # Non-numeric y -> fallback
    x, y, chart, _ = validate_llm_chart_choice(
        df, {"x": "category", "y": "category", "chart": "bar"}, "category", "revenue", "bar"
    )
    assert (x, y, chart) == ("category", "revenue", "bar")

    # Negative values with pie -> violates choose_chart -> fallback
    x, y, chart, _ = validate_llm_chart_choice(
        df, {"x": "category", "y": "profit", "chart": "pie", "insight": "Profit varies."},
        "category", "revenue", "bar"
    )
    assert (x, y, chart) == ("category", "revenue", "bar")

    # Valid choice
    x, y, chart, ins = validate_llm_chart_choice(
        df, {"x": "category", "y": "revenue", "chart": "pie", "insight": "Revenue by category."},
        "category", "revenue", "bar"
    )
    assert (x, y, chart, ins) == ("category", "revenue", "pie", "Revenue by category.")


def test_text_time_columns_choose_x_and_line():
    for col_name, vals in [
        ("month", ["April 2025", "May 2025", "June 2025"]),
        ("period_m", ["April 2025", "May 2025", "June 2025"]),
        ("period_q", ["Q1 2025", "Q2 2025", "Q3 2025"]),
        ("yr_label", ["2023", "2024", "2025"]),
        ("period_day", ["15 April 2025", "16 April 2025", "17 April 2025"]),
    ]:
        df = pd.DataFrame({
            "category": ["A", "B", "C"],
            col_name: vals,
            "revenue": [100.0, 200.0, 300.0],
        })
        cols = choose_columns(df)
        assert cols["x"] == col_name, f"Expected x={col_name}, got {cols['x']}"
        assert choose_chart(df, x=cols["x"], y=cols["y"]) == "line"
