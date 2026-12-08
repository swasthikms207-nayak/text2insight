import io
import json
import re
import uuid
from datetime import datetime
from typing import List, Tuple
import pandas as pd
import numpy as np
import pg8000.native
from fastapi import APIRouter, UploadFile, File, HTTPException, Query
from fastapi.responses import Response

from ..models import DatasetMeta, PostgresConnectRequest
from ..data.sample_data import (
    get_sample_saas_data,
    get_sample_ecommerce_data,
    get_sample_tech_financials
)
from ..engine.executor import clean_for_json

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

# In-memory storage for datasets and configs
DATASETS_CACHE: dict[str, pd.DataFrame] = {}
MULTI_DATASETS_CACHE: dict[str, dict[str, pd.DataFrame]] = {}
METADATA_CACHE: dict[str, DatasetMeta] = {}
POSTGRES_CONFIGS: dict[str, dict] = {}
ACTIVE_DATASET_ID: str = ""

def build_dataset_meta(dataset_id: str, name: str, source_type: str, df: pd.DataFrame) -> DatasetMeta:
    """Builds comprehensive dataset metadata including columns, types, and sample rows."""
    columns = []
    for col in df.columns:
        col_str = str(col)
        dtype_str = str(df[col].dtype).upper()
        if "INT" in dtype_str:
            clean_type = "INTEGER"
        elif "FLOAT" in dtype_str:
            clean_type = "FLOAT"
        elif "DATE" in dtype_str or "TIME" in dtype_str:
            clean_type = "DATETIME"
        elif "BOOL" in dtype_str:
            clean_type = "BOOLEAN"
        else:
            clean_type = "STRING"

        sample_vals = [clean_for_json(v) for v in df[col].dropna().head(3).tolist()]
        columns.append({
            "name": col_str,
            "type": clean_type,
            "sample": sample_vals
        })

    sample_rows = []
    for _, record in df.head(5).iterrows():
        sample_rows.append({str(k): clean_for_json(v) for k, v in record.items()})

    # Summary statistics for numeric columns
    summary = {}
    num_df = df.select_dtypes(include=[np.number])
    if not num_df.empty:
        desc = num_df.describe().to_dict()
        for metric_col, stats in desc.items():
            summary[metric_col] = {k: clean_for_json(round(v, 2)) for k, v in stats.items()}

    return DatasetMeta(
        id=dataset_id,
        name=name,
        source_type=source_type,
        row_count=len(df),
        column_count=len(df.columns),
        columns=columns,
        sample_rows=sample_rows,
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        summary_stats=summary
    )


def initialize_default_samples():
    """Initializes the three default sample datasets."""
    global ACTIVE_DATASET_ID
    # SaaS
    saas_df = get_sample_saas_data()
    saas_id = "sample-saas"
    DATASETS_CACHE[saas_id] = saas_df
    METADATA_CACHE[saas_id] = build_dataset_meta(saas_id, "SaaS Customer Subscriptions & Churn", "sample", saas_df)

    # E-Commerce
    ecom_df = get_sample_ecommerce_data()
    ecom_id = "sample-ecommerce"
    DATASETS_CACHE[ecom_id] = ecom_df
    METADATA_CACHE[ecom_id] = build_dataset_meta(ecom_id, "Global E-Commerce Sales & Deliveries", "sample", ecom_df)

    # Tech Financials
    tech_df = get_sample_tech_financials()
    tech_id = "sample-tech"
    DATASETS_CACHE[tech_id] = tech_df
    METADATA_CACHE[tech_id] = build_dataset_meta(tech_id, "Tech Giants Financial Performance (2024)", "sample", tech_df)

    # Default to SaaS
    if not ACTIVE_DATASET_ID:
        ACTIVE_DATASET_ID = saas_id

# Initialize on module import
# No sample datasets initialized by default
# initialize_default_samples()


@router.get("/samples")
def get_sample_datasets():
    """Returns available sample datasets (empty when samples are disabled)."""
    return []


@router.post("/load-sample/{sample_id}")
def load_sample_dataset(sample_id: str):
    """Activates one of the sample datasets."""
    global ACTIVE_DATASET_ID
    if sample_id not in DATASETS_CACHE:
        raise HTTPException(status_code=404, detail="Sample dataset not found.")
    ACTIVE_DATASET_ID = sample_id
    return {
        "message": f"Loaded dataset '{METADATA_CACHE[sample_id].name}'",
        "dataset": METADATA_CACHE[sample_id]
    }


def _clean_table_name(filename: str, existing: set) -> str:
    stem = re.sub(r"\.[^.]+$", "", filename or "table")
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", stem).strip("_").lower() or "table"
    if clean[0].isdigit():
        clean = f"t_{clean}"
    base = clean
    idx = 2
    while clean in existing or clean in ("df", "dataset"):
        clean = f"{base}_{idx}"
        idx += 1
    existing.add(clean)
    return clean


def _parse_uploaded_file(filename: str, content: bytes) -> Tuple[pd.DataFrame, str]:
    """Parses CSV, Excel (.xlsx, .xls), or JSON (.json, .jsonl) into a DataFrame."""
    try:
        lower_name = filename.lower()
        if lower_name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(content))
            source_type = "csv"
        elif lower_name.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(content))
            source_type = "excel"
        elif lower_name.endswith((".json", ".jsonl")):
            source_type = "json"
            raw_text = content.decode("utf-8", errors="replace").strip()
            try:
                parsed_json = json.loads(raw_text)
                if isinstance(parsed_json, list):
                    df = pd.DataFrame(parsed_json)
                elif isinstance(parsed_json, dict):
                    found_list = None
                    for key in ["data", "records", "items", "rows", "results", "table"]:
                        if key in parsed_json and isinstance(parsed_json[key], list) and len(parsed_json[key]) > 0:
                            found_list = parsed_json[key]
                            break
                    if found_list is not None:
                        df = pd.DataFrame(found_list)
                    else:
                        try:
                            df = pd.DataFrame(parsed_json)
                        except Exception:
                            df = pd.json_normalize(parsed_json)
                else:
                    raise ValueError("JSON must contain an array of objects or key-value mappings.")
            except (json.JSONDecodeError, ValueError):
                df = pd.read_json(io.StringIO(raw_text), lines=True)
        else:
            raw_str = content.decode("utf-8", errors="ignore").strip()
            if raw_str.startswith("{") or raw_str.startswith("["):
                try:
                    parsed = json.loads(raw_str)
                    if isinstance(parsed, list):
                        df = pd.DataFrame(parsed)
                    else:
                        df = pd.json_normalize(parsed)
                    source_type = "json"
                except Exception:
                    df = pd.read_csv(io.BytesIO(content))
                    source_type = "csv"
            else:
                df = pd.read_csv(io.BytesIO(content))
                source_type = "csv"
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse '{filename}': {str(e)}")

    if df.empty:
        raise HTTPException(status_code=400, detail=f"The uploaded file '{filename}' contains no data rows.")

    df.columns = [str(c) for c in df.columns]
    for col in df.columns:
        if df[col].dtype == object:
            has_nested = df[col].apply(lambda x: isinstance(x, (dict, list))).any()
            if has_nested:
                df[col] = df[col].apply(lambda x: json.dumps(x, default=str) if isinstance(x, (dict, list)) else x)

    return df, source_type


def _collect_multi_table_columns(tables_map: dict[str, pd.DataFrame]) -> list[dict]:
    """Collects table-prefixed column metadata across all tables in tables_map."""
    all_columns = []
    for tname, tdf in tables_map.items():
        t_meta = build_dataset_meta(tname, tname, "table", tdf)
        for col_info in t_meta.columns:
            all_columns.append({
                "name": f"{tname}.{col_info['name']}",
                "type": col_info["type"],
                "sample": col_info.get("sample", []),
            })
    return all_columns


def _build_multi_workspace(tables_map: dict[str, pd.DataFrame]) -> DatasetMeta:
    """Creates and activates a combined multi-table workspace from tables_map."""
    global ACTIVE_DATASET_ID
    all_columns = _collect_multi_table_columns(tables_map)

    first_df = next(iter(tables_map.values()))
    multi_id = f"multi-{uuid.uuid4().hex[:8]}"
    DATASETS_CACHE[multi_id] = first_df
    MULTI_DATASETS_CACHE[multi_id] = tables_map

    combined_name = f"{len(tables_map)} datasets ({', '.join(tables_map.keys())})"
    multi_meta = DatasetMeta(
        id=multi_id,
        name=combined_name,
        source_type="multi",
        row_count=sum(len(d) for d in tables_map.values()),
        column_count=len(all_columns),
        columns=all_columns,
        sample_rows=[
            {str(k): clean_for_json(v) for k, v in rec.items()}
            for rec in first_df.head(5).to_dict(orient="records")
        ],
        created_at=datetime.utcnow().isoformat() + "Z",
    )
    METADATA_CACHE[multi_id] = multi_meta
    ACTIVE_DATASET_ID = multi_id
    return multi_meta


def _existing_tables_for_merge() -> dict[str, pd.DataFrame]:
    """Returns existing tables from the active dataset when merging additional uploads."""
    if not ACTIVE_DATASET_ID:
        return {}
    if ACTIVE_DATASET_ID in MULTI_DATASETS_CACHE:
        return dict(MULTI_DATASETS_CACHE[ACTIVE_DATASET_ID])
    if ACTIVE_DATASET_ID in DATASETS_CACHE and ACTIVE_DATASET_ID in METADATA_CACHE:
        used: set = set()
        tname = _clean_table_name(METADATA_CACHE[ACTIVE_DATASET_ID].name, used)
        return {tname: DATASETS_CACHE[ACTIVE_DATASET_ID]}
    return {}


@router.post("/upload")
async def upload_dataset_file(
    file: UploadFile = File(...),
    merge: bool = Query(False),
):
    """Uploads CSV, Excel (.xlsx, .xls), or JSON (.json, .jsonl) dataset."""
    global ACTIVE_DATASET_ID
    filename = file.filename or "uploaded_dataset"
    content = await file.read()
    df, source_type = _parse_uploaded_file(filename, content)

    dataset_id = f"ds-{uuid.uuid4().hex[:8]}"
    DATASETS_CACHE[dataset_id] = df
    meta = build_dataset_meta(dataset_id, filename, source_type, df)
    METADATA_CACHE[dataset_id] = meta

    if merge and ACTIVE_DATASET_ID:
        tables_map = _existing_tables_for_merge()
        used = set(tables_map.keys())
        tname = _clean_table_name(filename, used)
        tables_map[tname] = df
        if len(tables_map) > 1:
            multi_meta = _build_multi_workspace(tables_map)
            return {
                "message": f"Added '{filename}' to combined workspace ({len(tables_map)} datasets).",
                "dataset": multi_meta,
            }

    ACTIVE_DATASET_ID = dataset_id
    return {
        "message": f"Successfully loaded '{filename}' ({len(df)} rows, {len(df.columns)} columns).",
        "dataset": meta
    }


@router.post("/upload-multiple")
async def upload_multiple_datasets(
    files: List[UploadFile] = File(...),
    merge: bool = Query(False),
):
    """Uploads multiple datasets at once into a combined multi-table workspace for cross-dataset analysis."""
    if not files:
        raise HTTPException(status_code=400, detail="No files were provided.")

    if len(files) == 1 and not (merge and ACTIVE_DATASET_ID):
        return await upload_dataset_file(files[0], merge=merge)

    tables_map: dict[str, pd.DataFrame] = _existing_tables_for_merge() if (merge and ACTIVE_DATASET_ID) else {}
    used_names: set = set(tables_map.keys())

    for f in files:
        filename = f.filename or "dataset"
        content = await f.read()
        df, source_type = _parse_uploaded_file(filename, content)
        tname = _clean_table_name(filename, used_names)
        tables_map[tname] = df

        single_id = f"ds-{uuid.uuid4().hex[:8]}"
        DATASETS_CACHE[single_id] = df
        METADATA_CACHE[single_id] = build_dataset_meta(single_id, filename, source_type, df)

    multi_meta = _build_multi_workspace(tables_map)
    return {
        "message": f"Successfully loaded {len(tables_map)} datasets for combined analysis.",
        "dataset": multi_meta,
        "tables": [
            {"name": t, "row_count": len(d), "column_count": len(d.columns)}
            for t, d in tables_map.items()
        ],
    }


@router.post("/connect-postgres")
def connect_postgres(req: PostgresConnectRequest):
    """Tests connection to PostgreSQL and fetches schema and preview rows."""
    global ACTIVE_DATASET_ID
    try:
        conn = pg8000.native.Connection(
            user=req.username,
            password=req.password or "",
            host=req.host,
            port=int(req.port),
            database=req.database,
            timeout=5
        )

        # List tables
        table_query = """
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public' 
            ORDER BY table_name;
        """
        table_rows = conn.run(table_query)
        tables = [r[0] for r in table_rows]

        if not tables:
            conn.close()
            raise HTTPException(status_code=400, detail="Connection successful, but no public tables were found in this database.")

        primary_table = req.table_name if req.table_name in tables else tables[0]
        preview_limit = 500 if len(tables) <= 10 else 200

        tables_map: dict[str, pd.DataFrame] = {}
        for tname in tables:
            quoted_table = '"' + tname.replace('"', '""') + '"'
            preview_query = f"SELECT * FROM {quoted_table} LIMIT {preview_limit};"
            preview_rows = conn.run(preview_query)
            col_names = [col["name"] for col in (conn.columns or [])]
            if not col_names:
                col_rows = conn.run(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = :tname
                    ORDER BY ordinal_position;
                    """,
                    tname=tname,
                )
                col_names = [r[0] for r in col_rows]
            tables_map[tname] = pd.DataFrame(preview_rows, columns=col_names)

        conn.close()

        dataset_id = f"pg-{uuid.uuid4().hex[:8]}"
        primary_df = tables_map[primary_table]
        all_columns = _collect_multi_table_columns(tables_map)
        display_name = (
            f"PostgreSQL: {primary_table}"
            if len(tables_map) == 1
            else f"PostgreSQL: {req.database} ({len(tables_map)} tables)"
        )

        DATASETS_CACHE[dataset_id] = primary_df
        MULTI_DATASETS_CACHE[dataset_id] = tables_map
        POSTGRES_CONFIGS[dataset_id] = req.model_dump()
        meta = DatasetMeta(
            id=dataset_id,
            name=display_name,
            source_type="postgres",
            row_count=sum(len(d) for d in tables_map.values()),
            column_count=len(all_columns),
            columns=all_columns,
            sample_rows=[
                {str(k): clean_for_json(v) for k, v in rec.items()}
                for rec in primary_df.head(5).to_dict(orient="records")
            ],
            created_at=datetime.utcnow().isoformat() + "Z",
        )
        METADATA_CACHE[dataset_id] = meta
        ACTIVE_DATASET_ID = dataset_id

        return {
            "message": f"Connected to PostgreSQL database '{req.database}'. Loaded {len(tables_map)} table(s).",
            "available_tables": tables,
            "selected_table": primary_table,
            "tables": [
                {"name": t, "row_count": len(d), "column_count": len(d.columns)}
                for t, d in tables_map.items()
            ],
            "dataset": meta
        }

    except Exception as e:
        raise HTTPException(status_code=400, detail=f"PostgreSQL connection failed: {str(e)}")


@router.get("/all")
def list_datasets():
    """Lists all registered individual datasets."""
    return [
        {
            "id": meta.id,
            "name": meta.name,
            "source_type": meta.source_type,
            "row_count": meta.row_count,
            "column_count": meta.column_count,
            "is_active": meta.id == ACTIVE_DATASET_ID
        }
        for meta in METADATA_CACHE.values()
        if meta.source_type != "multi"
    ]


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: str):
    """Removes a dataset from cache and updates the active dataset if needed."""
    global ACTIVE_DATASET_ID
    if dataset_id not in METADATA_CACHE:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    DATASETS_CACHE.pop(dataset_id, None)
    METADATA_CACHE.pop(dataset_id, None)
    MULTI_DATASETS_CACHE.pop(dataset_id, None)
    POSTGRES_CONFIGS.pop(dataset_id, None)

    remaining = [m for m in METADATA_CACHE.values() if m.source_type != "multi"]
    if not remaining:
        DATASETS_CACHE.clear()
        METADATA_CACHE.clear()
        MULTI_DATASETS_CACHE.clear()
        ACTIVE_DATASET_ID = ""
    elif ACTIVE_DATASET_ID == dataset_id or ACTIVE_DATASET_ID in MULTI_DATASETS_CACHE:
        if len(remaining) == 1:
            ACTIVE_DATASET_ID = remaining[0].id
        else:
            used: set = set()
            tables_map = {
                _clean_table_name(m.name, used): DATASETS_CACHE[m.id]
                for m in remaining if m.id in DATASETS_CACHE
            }
            _build_multi_workspace(tables_map)

    return {
        "message": "Dataset removed.",
        "active_dataset": METADATA_CACHE.get(ACTIVE_DATASET_ID),
    }


@router.get("/current")
def get_current_dataset():
    """Returns the metadata of current active dataset, or None if no dataset is loaded."""
    if not ACTIVE_DATASET_ID or ACTIVE_DATASET_ID not in METADATA_CACHE:
        return None
    return METADATA_CACHE[ACTIVE_DATASET_ID]


@router.get("/{dataset_id}")
def get_dataset_details(dataset_id: str):
    """Returns full metadata for a specific dataset."""
    if dataset_id not in METADATA_CACHE:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return METADATA_CACHE[dataset_id]


@router.get("/{dataset_id}/export")
def export_dataset_csv(dataset_id: str):
    """Exports dataset to downloadable CSV format."""
    if dataset_id not in DATASETS_CACHE:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    df = DATASETS_CACHE[dataset_id]
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={dataset_id}.csv"}
    )
