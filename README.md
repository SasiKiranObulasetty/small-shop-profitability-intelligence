# Small Shop Profitability Intelligence

An end-to-end Business Intelligence and Profit Analytics platform built with **FastAPI**, **pandas**, **SQLite**, and a responsive interactive dashboard. It helps small retail shop owners uncover **true Net Profit** after Cost of Goods Sold (COGS), discount leakage, customer/supplier returns, wastage/spoilage, and fixed operating overhead (rent, utilities, staff, packaging, delivery).

---

## Problem Statement

Most small shop owners track daily cash register sales and mistake top-line cash flow for profitability. In practice, margin erodes quietly across four hidden drains:

1. **Discount Leakage**: Late-day markdowns and ad-hoc promotions eroding retail price.
2. **Returns & Spoilage/Wastage**: Unrecoverable refunds and expired stock costing both lost revenue and sunk wholesale COGS.
3. **Wholesale Cost Creep**: Low-margin staples masking their true unit economics.
4. **Operating Overhead**: Monthly rent, refrigeration power, staff wages, and freight turning healthy gross profit into thin or negative net profit.

## Objectives & Key Features

- **Gross-to-Net P&L Waterfall Engine (`pandas` + SQLite)**:
  - Computes Gross Sales, Discount Leakage ($ & %), Returns Value & Return Rate %, Net Revenue, COGS, Wastage Cost, Gross Profit & Margin %, Operating Overhead, and True Net Profit & Margin %.
  - Supports proportional overhead allocation per SKU (`estimated_net_profit`) and restockable vs. non-restocked return accounting.
- **SKU Classification & Action Recommendations**:
  - Automatically classifies every SKU as **Star**, **Volume**, or **Bleeder**.
  - Generates tailored **pricing** and **reorder** recommendations (including `PAUSE REORDER` flags for loss-making Bleeders).
- **Automated Risk Alerts**:
  - Flags `LOSS_MAKING_SKU` (`critical`), `LOW_MARGIN_SKU` (`warning`), `HIGH_RETURN_RATE` (`warning`/`critical`), `HIGH_DISCOUNT_LEAKAGE` (`warning`), `HIGH_WASTAGE` (`warning`), and `LOW_STOCK` (`info`).
- **Interactive Executive BI Dashboard (`/`)**:
  - Filterable by date range and product category.
  - Executive P&L KPI cards, Gross-to-Net waterfall visualization, Category & Monthly margin breakdowns, searchable SKU Profitability Leaderboard, live Transaction/Expense/SKU entry forms, recent ledger audit tables, and one-click CSV export.

## Tech Stack

- **Backend**: Python 3.14, FastAPI, Pydantic v2, Uvicorn
- **Analytics & Data**: `pandas`, SQLite 3 (parameterized SQL with foreign-key constraints)
- **Frontend**: Vanilla HTML5, CSS3, ES6 JavaScript (served statically by FastAPI at `/`)
- **Testing**: `pytest`, FastAPI `TestClient` (`httpx`)
- **Deployment Ready**: Dockerfile, Docker Compose, Render blueprint (`deploy/`)

## Architecture

```mermaid
flowchart LR
    UI["Web Dashboard (index.html / app.js)"] -->|REST JSON & CSV| API["FastAPI App (backend/app.py)"]
    API --> VAL["Pydantic v2 Validation (backend/models.py)"]
    VAL --> LS["Ledger Service (backend/services/ledger_service.py)"]
    LS <-->|Parameterized SQL| DB[("SQLite Ledger (skus, transactions, expenses)")]
    CSV["Seed CSVs (data/*.csv)"] -->|Idempotent Startup Seed| DB
    LS -->|pandas DataFrames| PE["Profit Engine (backend/services/profit_engine.py)"]
    PE -->|Summary, Leaderboard, Breakdowns, Alerts| API
```

Additional documentation is available in:
- [Architecture Specification](docs/ARCHITECTURE.md)
- [Business Analysis & PRD](docs/BA_PRD.md)

## Directory Structure

```text
Small_Shop_Profitability_Intelligence/
├── backend/
│   ├── __init__.py
│   ├── app.py                  # FastAPI routes, lifespan startup, static UI mount
│   ├── config.py               # Environment-resolved DB, data, and frontend paths
│   ├── db.py                   # SQLite schema creation and idempotent CSV seeding
│   ├── models.py               # Pydantic v2 schemas & domain validation rules
│   └── services/
│       ├── __init__.py
│       ├── ledger_service.py   # Parameterized SQLite CRUD & DataFrame loaders
│       └── profit_engine.py    # Gross-to-Net P&L, SKU classification & alert engine
├── data/
│   ├── skus.csv                # 12 realistic neighborhood shop SKUs (zero PII)
│   ├── transactions.csv        # Multi-month sales, returns, and wastage ledger
│   └── expenses.csv            # Rent, utilities, staff, packaging, delivery overhead
├── deploy/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── render.yaml
│   └── .env.example
├── docs/
│   ├── ARCHITECTURE.md
│   └── BA_PRD.md
├── frontend/
│   ├── index.html              # Executive BI dashboard UI
│   ├── styles.css              # Responsive layout & semantic badges
│   └── app.js                  # API wiring, filters, waterfall, and forms
├── tests/
│   ├── conftest.py             # Isolated temporary SQLite DB fixtures
│   ├── test_api.py             # API integration, validation, filter & CSV export tests
│   └── test_profit_engine.py   # Exact P&L math, deduction invariants & alert triggers
├── .gitignore
├── requirements.txt
└── README.md
```

## Prerequisites & Local Setup

1. Create and activate a Python virtual environment (Python 3.11+ recommended):
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. (Optional) Copy environment variables template:
   ```bash
   cp deploy/.env.example .env
   ```

## Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SHOP_DB_PATH` | `data/shop_ledger.db` | Path to the SQLite ledger database file |
| `SHOP_DATA_DIR` | `data` | Directory containing `skus.csv`, `transactions.csv`, and `expenses.csv` |
| `SHOP_SEED_ON_STARTUP` | `true` | Seeds SQLite tables from CSV files on startup when `skus` is empty |

## Running the Application

Start the FastAPI server from the project root:

```bash
uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

Then open:
- **Dashboard UI**: `http://127.0.0.1:8000/`
- **Interactive API Docs (Swagger)**: `http://127.0.0.1:8000/docs`
- **Health Check**: `http://127.0.0.1:8000/health`

## API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Database connectivity & ledger record counts |
| `GET` | `/api/skus` | List all catalog SKUs |
| `POST` | `/api/skus` | Register a new SKU (`409` on duplicate ID) |
| `GET` | `/api/transactions` | Filterable list of sales, returns, and wastage |
| `POST` | `/api/transactions` | Record sale, return, or wastage (`404` missing SKU, `422` invalid qty/price/discount) |
| `GET` | `/api/expenses` | Filterable list of operating overhead expenses |
| `POST` | `/api/expenses` | Record an operating expense (`422` on non-positive amount) |
| `GET` | `/api/analytics/summary` | Executive Gross-to-Net P&L summary KPIs |
| `GET` | `/api/analytics/skus` | SKU Profitability Leaderboard (`Star` / `Volume` / `Bleeder` + recommendations) |
| `GET` | `/api/analytics/breakdown` | Category and monthly margin breakdowns |
| `GET` | `/api/analytics/alerts` | Automated low-margin, loss-making, return, discount & stock alerts |
| `GET` | `/api/analytics/export/skus.csv` | Downloadable CSV of SKU profitability metrics |

## Verified Test Results

Run the automated test suite from the project root:

```bash
python -m pytest tests -v
```

Verified locally: **17 passed, 0 failed** across `tests/test_profit_engine.py` (exact Gross-to-Net P&L math, discount/return/wastage/overhead deduction invariants, Star/Volume/Bleeder classification, loss-making SKU alert triggers) and `tests/test_api.py` (seeded & empty ledger integration, negative price/qty rejection, HTTP 404/409/422 error handling, date/category filtering, and CSV export).

## Deployment

Container and PaaS manifests are provided in `deploy/`:
- `deploy/Dockerfile` and `deploy/docker-compose.yml` for containerized deployment (ready for container environments; local Docker build was not executed because a Docker daemon is not installed on the local Windows host).
- `deploy/render.yaml` for Render web service deployment.

## Limitations

- Single-shop SQLite ledger without multi-user authentication or role-based access control.
- Overhead allocation to individual SKUs uses proportional gross sales share (`allocated_overhead`) rather than activity-based shelf-space or cold-storage metering.
- Seed CSVs contain synthetic neighborhood shop data for demonstration and portfolio evaluation.
