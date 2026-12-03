import sys
from pathlib import Path
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engine.executor import clean_result_df, df_to_json_result


def test_clean_result_df_formats_dates_and_rounds_floats():
    df = pd.DataFrame({
        "month_col": pd.to_datetime(["2025-04-01 00:00:00", "2025-05-01 00:00:00"]),
        "date_col": pd.to_datetime(["2025-04-15 00:00:00", "2025-05-20 00:00:00"]),
        "ts_col": pd.to_datetime(["2025-04-15 14:30:00", "2025-05-20 09:05:00"]),
        "revenue": [133392.4399999999, 450.125],
    })

    cleaned = clean_result_df(df)

    assert list(cleaned.columns) == ["month_col", "date_col", "ts_col", "revenue"]
    assert cleaned["month_col"].tolist() == ["April 2025", "May 2025"]
    assert cleaned["date_col"].tolist() == ["2025-04-15", "2025-05-20"]
    assert cleaned["ts_col"].tolist() == ["2025-04-15", "2025-05-20"]
    assert cleaned["revenue"].iloc[0] == 133392.44

    _, rows, _ = df_to_json_result(cleaned)
    assert rows[0]["month_col"] == "April 2025"
    assert rows[0]["date_col"] == "2025-04-15"
    assert rows[0]["revenue"] == 133392.44
