"""SQLite ledger CRUD operations and DataFrame loaders."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import HTTPException, status

from backend.db import get_connection
from backend.models import (
    ExpenseCreate,
    ExpenseResponse,
    SKUCreate,
    SKUResponse,
    TransactionCreate,
    TransactionResponse,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_skus(db_path: Path | None = None) -> list[SKUResponse]:
    """Return all SKUs ordered by sku_id."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT sku_id, name, category, unit_cost, unit_price,
                   stock_on_hand, reorder_point, supplier_name
            FROM skus
            ORDER BY sku_id ASC
            """
        ).fetchall()
    return [SKUResponse(**dict(r)) for r in rows]


def create_sku(payload: SKUCreate, db_path: Path | None = None) -> SKUResponse:
    """Insert a new SKU into the catalog."""
    with get_connection(db_path) as conn:
        try:
            conn.execute(
                """
                INSERT INTO skus (
                    sku_id, name, category, unit_cost, unit_price,
                    stock_on_hand, reorder_point, supplier_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.sku_id,
                    payload.name,
                    payload.category,
                    round(payload.unit_cost, 2),
                    round(payload.unit_price, 2),
                    payload.stock_on_hand,
                    payload.reorder_point,
                    payload.supplier_name,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"SKU '{payload.sku_id}' already exists",
            ) from exc

        row = conn.execute(
            """
            SELECT sku_id, name, category, unit_cost, unit_price,
                   stock_on_hand, reorder_point, supplier_name
            FROM skus
            WHERE sku_id = ?
            """,
            (payload.sku_id,),
        ).fetchone()
    return SKUResponse(**dict(row))


def list_transactions(
    sku_id: Optional[str] = None,
    tx_type: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 250,
    db_path: Path | None = None,
) -> list[TransactionResponse]:
    """Return filtered ledger transactions joined with SKU metadata."""
    clauses: list[str] = []
    params: list[object] = []

    if sku_id:
        clauses.append("t.sku_id = ?")
        params.append(sku_id)
    if tx_type:
        clauses.append("t.tx_type = ?")
        params.append(tx_type)
    if start_date:
        clauses.append("t.tx_date >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("t.tx_date <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT t.id, t.tx_date, t.tx_type, t.sku_id,
                   s.name AS sku_name, s.category AS category,
                   t.quantity, t.unit_price, t.unit_cost,
                   t.discount_amount, t.restocked, t.reason, t.created_at
            FROM transactions t
            JOIN skus s ON s.sku_id = t.sku_id
            {where_sql}
            ORDER BY t.tx_date DESC, t.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    results: list[TransactionResponse] = []
    for r in rows:
        item = dict(r)
        item["restocked"] = bool(item["restocked"])
        results.append(TransactionResponse(**item))
    return results


def create_transaction(
    payload: TransactionCreate, db_path: Path | None = None
) -> TransactionResponse:
    """Validate SKU existence, record a sale/return/wastage, and update stock."""
    with get_connection(db_path) as conn:
        sku = conn.execute(
            """
            SELECT sku_id, name, category, unit_cost, unit_price, stock_on_hand
            FROM skus
            WHERE sku_id = ?
            """,
            (payload.sku_id,),
        ).fetchone()
        if sku is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"SKU '{payload.sku_id}' not found",
            )

        if payload.tx_type == "wastage":
            resolved_price = 0.0
        elif payload.unit_price is not None:
            resolved_price = round(float(payload.unit_price), 2)
        else:
            resolved_price = round(float(sku["unit_price"]), 2)

        if payload.tx_type == "sale":
            line_gross = round(payload.quantity * resolved_price, 2)
            if payload.discount_amount > line_gross:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="discount_amount cannot exceed gross line total",
                )

        unit_cost = round(float(sku["unit_cost"]), 2)
        now = _now_iso()
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                tx_date, tx_type, sku_id, quantity, unit_price,
                unit_cost, discount_amount, restocked, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.tx_date.isoformat(),
                payload.tx_type,
                payload.sku_id,
                payload.quantity,
                resolved_price,
                unit_cost,
                round(float(payload.discount_amount), 2),
                1 if payload.restocked else 0,
                payload.reason,
                now,
            ),
        )
        tx_id = cursor.lastrowid

        current_stock = int(sku["stock_on_hand"])
        if payload.tx_type in ("sale", "wastage"):
            new_stock = max(0, current_stock - payload.quantity)
        elif payload.tx_type == "return" and payload.restocked:
            new_stock = current_stock + payload.quantity
        else:
            new_stock = current_stock

        if new_stock != current_stock:
            conn.execute(
                "UPDATE skus SET stock_on_hand = ? WHERE sku_id = ?",
                (new_stock, payload.sku_id),
            )

        row = conn.execute(
            """
            SELECT t.id, t.tx_date, t.tx_type, t.sku_id,
                   s.name AS sku_name, s.category AS category,
                   t.quantity, t.unit_price, t.unit_cost,
                   t.discount_amount, t.restocked, t.reason, t.created_at
            FROM transactions t
            JOIN skus s ON s.sku_id = t.sku_id
            WHERE t.id = ?
            """,
            (tx_id,),
        ).fetchone()

    item = dict(row)
    item["restocked"] = bool(item["restocked"])
    return TransactionResponse(**item)


def list_expenses(
    category: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 250,
    db_path: Path | None = None,
) -> list[ExpenseResponse]:
    """Return operating expenses ordered most recent first."""
    clauses: list[str] = []
    params: list[object] = []

    if category:
        clauses.append("category = ?")
        params.append(category)
    if start_date:
        clauses.append("expense_date >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("expense_date <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT id, expense_date, category, description, amount, created_at
            FROM expenses
            {where_sql}
            ORDER BY expense_date DESC, id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [ExpenseResponse(**dict(r)) for r in rows]


def create_expense(
    payload: ExpenseCreate, db_path: Path | None = None
) -> ExpenseResponse:
    """Persist an operating expense entry."""
    now = _now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO expenses (
                expense_date, category, description, amount, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.expense_date.isoformat(),
                payload.category,
                payload.description,
                round(float(payload.amount), 2),
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT id, expense_date, category, description, amount, created_at
            FROM expenses
            WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    return ExpenseResponse(**dict(row))


def load_analytics_frames(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
    db_path: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load SKUs, transactions, and expenses into clean pandas DataFrames."""
    sku_clauses: list[str] = []
    sku_params: list[object] = []
    if category:
        sku_clauses.append("category = ?")
        sku_params.append(category)
    sku_where = f"WHERE {' AND '.join(sku_clauses)}" if sku_clauses else ""

    tx_clauses: list[str] = []
    tx_params: list[object] = []
    if start_date:
        tx_clauses.append("t.tx_date >= ?")
        tx_params.append(start_date)
    if end_date:
        tx_clauses.append("t.tx_date <= ?")
        tx_params.append(end_date)
    if category:
        tx_clauses.append("s.category = ?")
        tx_params.append(category)
    tx_where = f"WHERE {' AND '.join(tx_clauses)}" if tx_clauses else ""

    exp_clauses: list[str] = []
    exp_params: list[object] = []
    if start_date:
        exp_clauses.append("expense_date >= ?")
        exp_params.append(start_date)
    if end_date:
        exp_clauses.append("expense_date <= ?")
        exp_params.append(end_date)
    exp_where = f"WHERE {' AND '.join(exp_clauses)}" if exp_clauses else ""

    with get_connection(db_path) as conn:
        sku_rows = conn.execute(
            f"""
            SELECT sku_id, name, category, unit_cost, unit_price,
                   stock_on_hand, reorder_point, supplier_name
            FROM skus
            {sku_where}
            ORDER BY sku_id ASC
            """,
            sku_params,
        ).fetchall()

        tx_rows = conn.execute(
            f"""
            SELECT t.id, t.tx_date, t.tx_type, t.sku_id,
                   s.name AS sku_name, s.category AS category,
                   t.quantity, t.unit_price, t.unit_cost,
                   t.discount_amount, t.restocked, t.reason
            FROM transactions t
            JOIN skus s ON s.sku_id = t.sku_id
            {tx_where}
            ORDER BY t.tx_date ASC, t.id ASC
            """,
            tx_params,
        ).fetchall()

        exp_rows = conn.execute(
            f"""
            SELECT id, expense_date, category, description, amount
            FROM expenses
            {exp_where}
            ORDER BY expense_date ASC, id ASC
            """,
            exp_params,
        ).fetchall()

    sku_cols = [
        "sku_id",
        "name",
        "category",
        "unit_cost",
        "unit_price",
        "stock_on_hand",
        "reorder_point",
        "supplier_name",
    ]
    tx_cols = [
        "id",
        "tx_date",
        "tx_type",
        "sku_id",
        "sku_name",
        "category",
        "quantity",
        "unit_price",
        "unit_cost",
        "discount_amount",
        "restocked",
        "reason",
    ]
    exp_cols = ["id", "expense_date", "category", "description", "amount"]

    sku_df = pd.DataFrame([dict(r) for r in sku_rows], columns=sku_cols)
    tx_df = pd.DataFrame([dict(r) for r in tx_rows], columns=tx_cols)
    exp_df = pd.DataFrame([dict(r) for r in exp_rows], columns=exp_cols)

    if not sku_df.empty:
        sku_df["unit_cost"] = sku_df["unit_cost"].astype(float)
        sku_df["unit_price"] = sku_df["unit_price"].astype(float)
        sku_df["stock_on_hand"] = sku_df["stock_on_hand"].astype(int)
        sku_df["reorder_point"] = sku_df["reorder_point"].astype(int)

    if not tx_df.empty:
        tx_df["quantity"] = tx_df["quantity"].astype(int)
        tx_df["unit_price"] = tx_df["unit_price"].astype(float)
        tx_df["unit_cost"] = tx_df["unit_cost"].astype(float)
        tx_df["discount_amount"] = tx_df["discount_amount"].astype(float)
        tx_df["restocked"] = tx_df["restocked"].astype(int)

    if not exp_df.empty:
        exp_df["amount"] = exp_df["amount"].astype(float)

    return sku_df, tx_df, exp_df


def get_health_counts(db_path: Path | None = None) -> dict[str, int]:
    """Return row counts for health diagnostics."""
    with get_connection(db_path) as conn:
        sku_count = conn.execute("SELECT COUNT(*) FROM skus").fetchone()[0]
        tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        exp_count = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
    return {
        "sku_count": int(sku_count),
        "transaction_count": int(tx_count),
        "expense_count": int(exp_count),
    }
