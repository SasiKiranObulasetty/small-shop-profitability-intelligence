# System Architecture — Small Shop Profitability Intelligence

## 1. Architectural Overview

Small Shop Profitability Intelligence uses a three-layer architecture designed for zero-configuration local execution, clean separation of concerns, and deterministic financial accounting:

1. **Presentation Layer (`frontend/`)**: Single-page responsive HTML/CSS/JS BI dashboard served directly by FastAPI at `/` and `/static/*`.
2. **Application & API Layer (`backend/app.py`, `backend/models.py`)**: FastAPI REST service with Pydantic v2 validation, `lifespan` database initialization, CSV export streaming, and structured HTTP error semantics (`404`, `409`, `422`).
3. **Domain & Persistence Layer (`backend/services/`, `backend/db.py`, `data/`)**:
   - `ledger_service.py`: Parameterized SQLite CRUD operations (`skus`, `transactions`, `expenses`) with atomic stock adjustments and DataFrame loaders.
   - `profit_engine.py`: Pure `pandas` analytics engine computing Gross-to-Net P&L waterfalls, SKU classification (`Star`, `Volume`, `Bleeder`), pricing/reorder recommendations, category & monthly margin rollups, and automated risk alerts.

## 2. System Flow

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

## 3. Financial Accounting & Profit Formulas

For any selected window and category filter:

- **Gross Sales** = $\sum (\text{quantity} \times \text{unit\_price})$ across `sale` transactions
- **Discount Leakage** = $\sum \text{discount\_amount}$ across `sale` transactions
- **Discount Leakage %** = $(\text{Discount Leakage} / \text{Gross Sales}) \times 100$
- **Returns Value** = $\sum (\text{quantity} \times \text{unit\_price})$ across `return` transactions
- **Return Rate %** = $(\text{Returned Units} / \text{Sold Units}) \times 100$
- **Net Revenue** = $\text{Gross Sales} - \text{Discount Leakage} - \text{Returns Value}$
- **COGS** = $\sum (\text{quantity} \times \text{unit\_cost})$ on `sale` $-$ $\sum (\text{quantity} \times \text{unit\_cost})$ on `restocked` returns
- **Wastage Cost** = $\sum (\text{quantity} \times \text{unit\_cost})$ on `wastage` entries
- **Gross Profit** = $\text{Net Revenue} - \text{COGS} - \text{Wastage Cost}$
- **Operating Overhead** = $\sum \text{amount}$ across `expenses` (rent, utilities, staff, packaging, delivery, maintenance)
- **Net Profit** = $\text{Gross Profit} - \text{Operating Overhead}$

## 4. SKU Classification Matrix

| Class | Rule | Business Meaning |
| :--- | :--- | :--- |
| **Bleeder** | Active SKU with `gross_profit <= 0`, `estimated_net_profit < 0`, `gross_margin_pct < 10%`, `return_rate_pct > 15%`, or `discount_leakage_pct > 20%` | Value-destroying item requiring price lift, markdown cap, or supplier audit |
| **Star** | Non-Bleeder active SKU with `gross_margin_pct >= 28%` and `gross_profit >= median_gross_profit` | High-margin profit engine to protect and feature prominently |
| **Volume** | All other profitable or newly listed SKUs | Steady traffic driver; candidate for modest price lift or bundling |
