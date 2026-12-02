# Text2Insight 📊
### Natural Language AI Data Analyst & Safe Execution Sandbox

**Text2Insight** is a full-stack data analytics application built with a **Python FastAPI** backend and a **React + Recharts** frontend. It translates natural language questions into executable SQL or Pandas code, runs the code inside a multi-layered safety sandbox, and delivers interactive data tables, dynamic charts, and executive insights styled in a refined **monochromatic blue** theme (`#1A73E8` primary).

---

## ✨ Key Features

- **Multi-Source Data Ingestion (Import-First Workflow):**
  - 🚀 **Import-First Landing Page:** Opens directly on the **Import / Switch Dataset** view (`ImportSwitchPage`) so you can upload a file or connect a database before entering the analytics workspace.
  - 📁 **CSV, Excel & JSON Uploads:** Instant drag-and-drop ingestion with automatic column data type inference (`INTEGER`, `FLOAT`, `DATETIME`, `STRING`, `BOOLEAN`) and schema preview.
  - 🐘 **PostgreSQL Connection:** Connect directly to any PostgreSQL database with credentials or connection strings.

- **Natural Language to Code (SQL & Pandas):**
  - **Google Gemini Integration:** Connect your Gemini API Key (`gemini-3.8-flash` or `gemini-3.5-flash-lite`) for multi-step analytical reasoning.
  - **Groq API Integration:** Connect your Groq API Key (`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, or `openai/gpt-oss-20b`) for ultra-low latency LPU analytical code generation.
  - **Qwen Cloud Integration:** Connect via Alibaba DashScope (`qwen-2.5-coder-32b-instruct`, `qwen-plus`, `qwen-turbo`) or Groq (`qwen/qwen3.8-27b`).
  - **Local Qwen (Ollama / QLoRA):** Run 100% offline with zero API keys using a local Ollama instance (`text2insight-qwen` or `qwen2.5-coder:7b`).
  - **Built-in Smart Local Engine:** Fully functional out of the box with zero external API key requirements. Handles aggregations, group-bys, top-N rankings, date trends, and complex comparisons.

- **Multi-Layered Safety Sandbox:**
  - 🛡️ **Read-Only SQL Enforcement:** Validates that queries strictly start with `SELECT` or `WITH`. Detects and blocks any DDL/DML mutation attempts (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `ATTACH`, `COPY`, etc.) and stacked semicolon injections.
  - 🔒 **Python AST Sandbox for Pandas:** Analyzes the Abstract Syntax Tree before execution. Strips imports, blocks calls to `os`, `sys`, `subprocess`, `socket`, `open()`, `eval()`, `exec()`, and forbids disk-writing Pandas export methods (`to_csv`, `to_excel`, `to_sql`).
  - ⏱️ **Execution Timeouts:** 5.0-second watchdog execution timeout protects against infinite loops and heavy unindexed scans.

- **Comprehensive Analytical Output:**
  - 💡 **Executive Insight Card:** Generates a headline summary, key metric badges (e.g. leader, average, total), and actionable takeaway bullets.
  - 📈 **Smart Chart Selection & Interactive Charts (Recharts):** Deterministic `choose_columns` and `choose_chart` rules select the best chart (`bar`, `line`, `pie`, or `none` when a chart adds no value, such as single-value, text-only, empty, or >50-row results), excluding ID-like columns from numeric axes. When multiple numeric candidates exist, a single combined LLM call refines axes, chart type, and insight with rule-based validation & fallback. Includes **Type**, **X**, and **Y** override dropdowns in the UI.
  - 📋 **Data Table:** Continuous scrollable table with sticky header, client-side sorting, column visibility toggle, column type badges, cross-field search filter, and 1-click CSV export.
  - 📄 **1-Click PDF Report Export:** Immediately downloads a formatted multi-page PDF analysis report (`POST /api/query/export-pdf`) containing the executive insight, embedded chart visualization (omitted cleanly when `chart_type` is `"none"`), data table, and executed code.
  - 💻 **Code & Sandbox Inspector:** Review the exact executed code with execution time (in ms), safety audit verification details, and an **in-browser code editor** to edit code and re-run safely.

- **Design & Aesthetics:**
  - Designed with Google-style **monochromatic blue** aesthetics:
    - Primary: `#1A73E8`
    - Secondary Accents: `#1557B0`, `#4285F4`, `#8AB4F8`, `#0D47A1`
    - Light Tints: `#E8F0FE`, `#D2E3FC`
    - Canvas & Surfaces: `#F8FAFD`, `#FFFFFF`
    - Typography: Clean Inter & JetBrains Mono

---

## 🏗️ Architecture

```
mini_project/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app with CORS & static file mount
│   │   ├── models.py            # Pydantic data schemas
│   │   ├── routers/
│   │   │   ├── datasets.py      # Uploads, PostgreSQL connection, samples
│   │   │   └── query.py         # Query execution & custom code re-run
│   │   ├── engine/
│   │   │   ├── safety.py        # SQL sanitizer & Pandas AST sandbox
│   │   │   ├── executor.py      # DuckDB & pg8000 safe runner
│   │   │   ├── generator.py     # Gemini / Groq / Ollama code & JSON gen
│   │   │   ├── insights.py      # Column/chart selection & insight gen
│   │   │   └── pdf_report.py    # Pure-Python PDF 1.4 report generator
│   ├── tests/
│   │   └── test_choose_chart.py # Unit tests for chart & column rules
│   ├── test_backend.py          # Backend test suite
│   └── venv/                    # Python virtual environment
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── Navbar.jsx       # Header, active dataset badge, navigation
│   │   │   ├── ImportSwitchPage.jsx # Import-first landing & schema preview
│   │   │   ├── QuerySection.jsx # Natural language input & starter chips
│   │   │   ├── InsightCard.jsx  # Structured summary & metric badges
│   │   │   ├── ChartView.jsx    # Recharts visualization & axis/type overrides
│   │   │   ├── DataTable.jsx    # Scrollable, searchable, exportable table
│   │   │   ├── CodeInspector.jsx# Code viewer, editor & safety audit
│   │   │   └── DatasetModal.jsx # Quick file upload & PostgreSQL modal
│   │   ├── App.jsx              # Main React dashboard application
│   │   └── index.css            # Monochromatic blue theme styling
│   ├── vite.config.js           # Vite config with API proxy
│   └── dist/                    # Compiled production assets
└── run_app.py                   # One-click launcher
```

---

## 🚀 Getting Started

### 1. Quick Launch (Unified Server)
The backend is configured to serve both the REST API and the compiled React frontend simultaneously on port `8000`:

```bash
# Run the launcher
python run_app.py
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

---

### 2. Running in Development Mode

#### Start FastAPI Backend:
```bash
cd backend
venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

#### Start Vite React Frontend:
```bash
cd frontend
npm run dev
```
Open **[http://localhost:5173](http://localhost:5173)**. All `/api` requests are automatically proxied to the backend on port `8000`.

---

## 🧪 Testing Backend & Sandbox
Run the automated test suite verifying SQL generation, DuckDB execution, Pandas AST validation, and security sandbox attack blocking:

```bash
backend\venv\Scripts\python.exe backend\test_backend.py
```

---

## 🔒 Security Guarantees

| Category | Protection Mechanism |
| :--- | :--- |
| **SQL Mutations** | Queries not beginning with `SELECT` or `WITH` are rejected. All DDL/DML keywords (`DROP`, `DELETE`, `UPDATE`, `ALTER`, `CREATE`, etc.) are blocked. |
| **SQL Injection** | Multiple statements separated by semicolons are stripped and blocked. |
| **Pandas AST Sandbox** | Blocks all `import` statements, `open()`, `eval()`, `exec()`, `os`, `sys`, `subprocess`, `requests`, and export methods (`to_csv`, `to_excel`). |
| **Execution Timeouts** | Thread-isolated execution with 5-second watchdog timer prevents CPU exhaustion or hang conditions. |
| **PostgreSQL Isolation** | Runs inside an enforced `SET TRANSACTION READ ONLY` session with server statement timeout. |
