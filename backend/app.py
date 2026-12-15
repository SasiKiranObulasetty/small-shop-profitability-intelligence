"""FastAPI application serving the REST API and static frontend dashboard."""

from __future__ import annotations

import io
from contextlib import asynccontextmanager
from typing import Optional

import pandas as pd
from fastapi import FastAPI, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND_DIR
from backend.db import init_db
from backend.models import (
    AlertsResponse,
    BreakdownResponse,
    ExpenseCreate,
    ExpenseResponse,
    ProfitSummaryResponse,
    SKUCreate,
    SKUProfitabilityRow,
    SKUResponse,
    TransactionCreate,
    TransactionResponse,
)
from backend.services import ledger_service, profit_engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and seed demo data if empty."""
    init_db()
    yield


app = FastAPI(
    title="Small Shop Profitability Intelligence",
    description=(
        "Gross-to-Net P&L ledger, SKU margin classification (Star/Volume/Bleeder), "
        "discount/return leakage tracking, and automated risk alerts."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the interactive executive profitability dashboard."""
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.exists():
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": "Frontend assets not found"},
        )
    return FileResponse(index_file)


@app.get("/health", tags=["System"])
def health_check() -> dict[str, object]:
    """Check database connectivity and ledger row counts."""
    counts = ledger_service.get_health_counts()
    return {
        "status": "ok",
        "database": "connected",
        **counts,
    }


@app.get("/api/skus", response_model=list[SKUResponse], tags=["Catalog"])
def get_skus() -> list[SKUResponse]:
    """List all SKUs in the shop catalog."""
    return ledger_service.list_skus()


@app.post(
    "/api/skus",
    response_model=SKUResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Catalog"],
)
def post_sku(payload: SKUCreate) -> SKUResponse:
    """Create a new SKU catalog record."""
    return ledger_service.create_sku(payload)


@app.get(
    "/api/transactions",
    response_model=list[TransactionResponse],
    tags=["Ledger"],
)
def get_transactions(
    sku_id: Optional[str] = Query(None),
    tx_type: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(250, ge=1, le=2000),
) -> list[TransactionResponse]:
    """List sales, returns, and wastage ledger records."""
    return ledger_service.list_transactions(
        sku_id=sku_id,
        tx_type=tx_type,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@app.post(
    "/api/transactions",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Ledger"],
)
def post_transaction(payload: TransactionCreate) -> TransactionResponse:
    """Record a new sale, return, or wastage entry."""
    return ledger_service.create_transaction(payload)


@app.get("/api/expenses", response_model=list[ExpenseResponse], tags=["Ledger"])
def get_expenses(
    category: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    limit: int = Query(250, ge=1, le=2000),
) -> list[ExpenseResponse]:
    """List operating expenses."""
    return ledger_service.list_expenses(
        category=category,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@app.post(
    "/api/expenses",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Ledger"],
)
def post_expense(payload: ExpenseCreate) -> ExpenseResponse:
    """Record a new operating expense."""
    return ledger_service.create_expense(payload)


@app.get(
    "/api/analytics/summary",
    response_model=ProfitSummaryResponse,
    tags=["Analytics"],
)
def get_profit_summary(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
) -> ProfitSummaryResponse:
    """Compute Gross-to-Net executive P&L summary."""
    sku_df, tx_df, exp_df = ledger_service.load_analytics_frames(
        start_date=start_date,
        end_date=end_date,
        category=category,
    )
    return profit_engine.compute_profit_summary(sku_df, tx_df, exp_df)


@app.get(
    "/api/analytics/skus",
    response_model=list[SKUProfitabilityRow],
    tags=["Analytics"],
)
def get_sku_leaderboard(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    classification: Optional[str] = Query(None),
) -> list[SKUProfitabilityRow]:
    """Return SKU profitability leaderboard with Star/Volume/Bleeder classifications."""
    sku_df, tx_df, exp_df = ledger_service.load_analytics_frames(
        start_date=start_date,
        end_date=end_date,
        category=category,
    )
    rows = profit_engine.compute_sku_profitability(sku_df, tx_df, exp_df)
    if classification:
        rows = [r for r in rows if r.classification.lower() == classification.lower()]
    return rows


@app.get(
    "/api/analytics/breakdown",
    response_model=BreakdownResponse,
    tags=["Analytics"],
)
def get_profit_breakdown(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
) -> BreakdownResponse:
    """Return margin breakdown by category and calendar month."""
    sku_df, tx_df, exp_df = ledger_service.load_analytics_frames(
        start_date=start_date,
        end_date=end_date,
        category=category,
    )
    return profit_engine.compute_breakdowns(sku_df, tx_df, exp_df)


@app.get(
    "/api/analytics/alerts",
    response_model=AlertsResponse,
    tags=["Analytics"],
)
def get_profit_alerts(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
) -> AlertsResponse:
    """Return automated low-margin, loss-making, return, discount, and stock alerts."""
    sku_df, tx_df, exp_df = ledger_service.load_analytics_frames(
        start_date=start_date,
        end_date=end_date,
        category=category,
    )
    sku_rows = profit_engine.compute_sku_profitability(sku_df, tx_df, exp_df)
    return profit_engine.generate_alerts(sku_rows)


@app.get("/api/analytics/export/skus.csv", tags=["Analytics"])
def export_sku_profitability_csv(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
) -> StreamingResponse:
    """Export the computed SKU profitability table as CSV."""
    sku_df, tx_df, exp_df = ledger_service.load_analytics_frames(
        start_date=start_date,
        end_date=end_date,
        category=category,
    )
    rows = profit_engine.compute_sku_profitability(sku_df, tx_df, exp_df)
    export_df = pd.DataFrame([r.model_dump() for r in rows])
    buf = io.StringIO()
    export_df.to_csv(buf, index=False)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="sku_profitability_report.csv"'
        },
    )
