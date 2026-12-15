"""Unit tests for Gross-to-Net profit math, accounting invariants, and alerts."""

from __future__ import annotations

import pandas as pd
import pytest

from backend.services.profit_engine import (
    compute_breakdowns,
    compute_profit_summary,
    compute_sku_profitability,
    generate_alerts,
)


def _make_skus() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "sku_id": "SKU-STAR",
                "name": "Specialty Coffee",
                "category": "Beverages",
                "unit_cost": 5.00,
                "unit_price": 15.00,
                "stock_on_hand": 40,
                "reorder_point": 10,
                "supplier_name": "RoastCo",
            },
            {
                "sku_id": "SKU-VOL",
                "name": "Daily Milk",
                "category": "Dairy",
                "unit_cost": 1.60,
                "unit_price": 2.00,
                "stock_on_hand": 50,
                "reorder_point": 15,
                "supplier_name": "FarmCo",
            },
            {
                "sku_id": "SKU-BLEED",
                "name": "Delicate Berries",
                "category": "Fresh Produce",
                "unit_cost": 3.00,
                "unit_price": 4.00,
                "stock_on_hand": 5,
                "reorder_point": 12,
                "supplier_name": "BerryFarms",
            },
        ]
    )


def test_empty_ledger_returns_zero_metrics() -> None:
    sku_df = pd.DataFrame(
        columns=[
            "sku_id",
            "name",
            "category",
            "unit_cost",
            "unit_price",
            "stock_on_hand",
            "reorder_point",
            "supplier_name",
        ]
    )
    tx_df = pd.DataFrame(
        columns=[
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
    )
    exp_df = pd.DataFrame(columns=["id", "expense_date", "category", "description", "amount"])

    summary = compute_profit_summary(sku_df, tx_df, exp_df)
    assert summary.gross_sales == 0.0
    assert summary.net_revenue == 0.0
    assert summary.gross_profit == 0.0
    assert summary.net_profit == 0.0
    assert summary.gross_margin_pct == 0.0
    assert summary.net_margin_pct == 0.0
    assert summary.return_rate_pct == 0.0
    assert summary.discount_leakage_pct == 0.0


def test_exact_gross_to_net_waterfall_math() -> None:
    sku_df = _make_skus().iloc[[0]].copy()
    tx_df = pd.DataFrame(
        [
            {
                "id": 1,
                "tx_date": "2026-11-05",
                "tx_type": "sale",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 10,
                "unit_price": 15.00,
                "unit_cost": 5.00,
                "discount_amount": 15.00,
                "restocked": 0,
                "reason": "Promo",
            },
            {
                "id": 2,
                "tx_date": "2026-11-06",
                "tx_type": "return",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 1,
                "unit_price": 15.00,
                "unit_cost": 5.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "Damaged bag",
            },
            {
                "id": 3,
                "tx_date": "2026-11-07",
                "tx_type": "wastage",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 2,
                "unit_price": 0.0,
                "unit_cost": 5.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "Spill",
            },
        ]
    )
    exp_df = pd.DataFrame(
        [
            {
                "id": 1,
                "expense_date": "2026-11-01",
                "category": "Rent",
                "description": "Shop rent",
                "amount": 40.00,
            }
        ]
    )

    s = compute_profit_summary(sku_df, tx_df, exp_df)
    # Gross sales = 10 * 15 = 150.00
    # Discounts = 15.00; Returns = 1 * 15 = 15.00 -> Net revenue = 120.00
    # COGS = 10 * 5 = 50.00; Wastage = 2 * 5 = 10.00 -> Gross profit = 120 - 50 - 10 = 60.00
    # Operating expenses = 40.00 -> Net profit = 20.00
    assert s.gross_sales == pytest.approx(150.00)
    assert s.total_discounts == pytest.approx(15.00)
    assert s.discount_leakage_pct == pytest.approx(10.00)
    assert s.total_returns == pytest.approx(15.00)
    assert s.return_rate_pct == pytest.approx(10.00)
    assert s.net_revenue == pytest.approx(120.00)
    assert s.total_cogs == pytest.approx(50.00)
    assert s.wastage_cost == pytest.approx(10.00)
    assert s.gross_profit == pytest.approx(60.00)
    assert s.gross_margin_pct == pytest.approx(50.00)
    assert s.operating_expenses == pytest.approx(40.00)
    assert s.net_profit == pytest.approx(20.00)
    assert s.net_margin_pct == pytest.approx(16.67)


def test_discount_deduction_invariant() -> None:
    sku_df = _make_skus().iloc[[0]].copy()
    base_tx = pd.DataFrame(
        [
            {
                "id": 1,
                "tx_date": "2026-11-10",
                "tx_type": "sale",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 10,
                "unit_price": 15.00,
                "unit_cost": 5.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "",
            }
        ]
    )
    exp_df = pd.DataFrame(columns=["id", "expense_date", "category", "description", "amount"])

    base = compute_profit_summary(sku_df, base_tx, exp_df)
    discounted_tx = base_tx.copy()
    discount = 22.50
    discounted_tx["discount_amount"] = discount
    after = compute_profit_summary(sku_df, discounted_tx, exp_df)

    assert after.gross_sales == pytest.approx(base.gross_sales)
    assert after.total_discounts == pytest.approx(base.total_discounts + discount)
    assert after.net_revenue == pytest.approx(base.net_revenue - discount)
    assert after.gross_profit == pytest.approx(base.gross_profit - discount)
    assert after.net_profit == pytest.approx(base.net_profit - discount)


def test_return_deduction_and_restock_invariant() -> None:
    sku_df = _make_skus().iloc[[0]].copy()
    sale_row = {
        "id": 1,
        "tx_date": "2026-11-10",
        "tx_type": "sale",
        "sku_id": "SKU-STAR",
        "sku_name": "Specialty Coffee",
        "category": "Beverages",
        "quantity": 10,
        "unit_price": 15.00,
        "unit_cost": 5.00,
        "discount_amount": 0.0,
        "restocked": 0,
        "reason": "",
    }
    exp_df = pd.DataFrame(columns=["id", "expense_date", "category", "description", "amount"])
    base = compute_profit_summary(sku_df, pd.DataFrame([sale_row]), exp_df)

    # Non-restocked return of 2 units @ $15.00 = $30.00 loss
    unrestocked_return = {
        "id": 2,
        "tx_date": "2026-11-11",
        "tx_type": "return",
        "sku_id": "SKU-STAR",
        "sku_name": "Specialty Coffee",
        "category": "Beverages",
        "quantity": 2,
        "unit_price": 15.00,
        "unit_cost": 5.00,
        "discount_amount": 0.0,
        "restocked": 0,
        "reason": "Damaged",
    }
    after_unrestocked = compute_profit_summary(
        sku_df, pd.DataFrame([sale_row, unrestocked_return]), exp_df
    )
    assert after_unrestocked.net_revenue == pytest.approx(base.net_revenue - 30.00)
    assert after_unrestocked.total_cogs == pytest.approx(base.total_cogs)
    assert after_unrestocked.gross_profit == pytest.approx(base.gross_profit - 30.00)
    assert after_unrestocked.net_profit == pytest.approx(base.net_profit - 30.00)

    # Restocked return credits back COGS of 2 * $5.00 = $10.00
    restocked_return = {**unrestocked_return, "restocked": 1, "reason": "Unopened"}
    after_restocked = compute_profit_summary(
        sku_df, pd.DataFrame([sale_row, restocked_return]), exp_df
    )
    assert after_restocked.net_revenue == pytest.approx(base.net_revenue - 30.00)
    assert after_restocked.total_cogs == pytest.approx(base.total_cogs - 10.00)
    assert after_restocked.gross_profit == pytest.approx(base.gross_profit - 20.00)


def test_wastage_and_overhead_invariants() -> None:
    sku_df = _make_skus().iloc[[0]].copy()
    sale_df = pd.DataFrame(
        [
            {
                "id": 1,
                "tx_date": "2026-11-10",
                "tx_type": "sale",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 10,
                "unit_price": 15.00,
                "unit_cost": 5.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "",
            }
        ]
    )
    empty_exp = pd.DataFrame(columns=["id", "expense_date", "category", "description", "amount"])
    base = compute_profit_summary(sku_df, sale_df, empty_exp)

    wastage_df = pd.concat(
        [
            sale_df,
            pd.DataFrame(
                [
                    {
                        "id": 2,
                        "tx_date": "2026-11-12",
                        "tx_type": "wastage",
                        "sku_id": "SKU-STAR",
                        "sku_name": "Specialty Coffee",
                        "category": "Beverages",
                        "quantity": 3,
                        "unit_price": 0.0,
                        "unit_cost": 5.00,
                        "discount_amount": 0.0,
                        "restocked": 0,
                        "reason": "Expired",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    after_wastage = compute_profit_summary(sku_df, wastage_df, empty_exp)
    assert after_wastage.wastage_cost == pytest.approx(15.00)
    assert after_wastage.gross_profit == pytest.approx(base.gross_profit - 15.00)
    assert after_wastage.net_profit == pytest.approx(base.net_profit - 15.00)

    exp_df = pd.DataFrame(
        [
            {
                "id": 1,
                "expense_date": "2026-11-15",
                "category": "Utilities",
                "description": "Power",
                "amount": 25.00,
            }
        ]
    )
    after_opex = compute_profit_summary(sku_df, wastage_df, exp_df)
    assert after_opex.gross_profit == pytest.approx(after_wastage.gross_profit)
    assert after_opex.net_profit == pytest.approx(after_wastage.net_profit - 25.00)


def test_sku_classification_and_loss_making_alert_trigger() -> None:
    sku_df = _make_skus()
    tx_df = pd.DataFrame(
        [
            # Star: high margin (66.7%), strong profit
            {
                "id": 1,
                "tx_date": "2026-11-02",
                "tx_type": "sale",
                "sku_id": "SKU-STAR",
                "sku_name": "Specialty Coffee",
                "category": "Beverages",
                "quantity": 20,
                "unit_price": 15.00,
                "unit_cost": 5.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "",
            },
            # Volume: moderate margin (20%), healthy
            {
                "id": 2,
                "tx_date": "2026-11-03",
                "tx_type": "sale",
                "sku_id": "SKU-VOL",
                "sku_name": "Daily Milk",
                "category": "Dairy",
                "quantity": 80,
                "unit_price": 2.00,
                "unit_cost": 1.60,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "",
            },
            # Bleeder: returns + wastage turn gross profit negative
            {
                "id": 3,
                "tx_date": "2026-11-04",
                "tx_type": "sale",
                "sku_id": "SKU-BLEED",
                "sku_name": "Delicate Berries",
                "category": "Fresh Produce",
                "quantity": 10,
                "unit_price": 4.00,
                "unit_cost": 3.00,
                "discount_amount": 6.00,
                "restocked": 0,
                "reason": "Markdown",
            },
            {
                "id": 4,
                "tx_date": "2026-11-05",
                "tx_type": "return",
                "sku_id": "SKU-BLEED",
                "sku_name": "Delicate Berries",
                "category": "Fresh Produce",
                "quantity": 3,
                "unit_price": 4.00,
                "unit_cost": 3.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "Mold",
            },
            {
                "id": 5,
                "tx_date": "2026-11-06",
                "tx_type": "wastage",
                "sku_id": "SKU-BLEED",
                "sku_name": "Delicate Berries",
                "category": "Fresh Produce",
                "quantity": 4,
                "unit_price": 0.0,
                "unit_cost": 3.00,
                "discount_amount": 0.0,
                "restocked": 0,
                "reason": "Spoiled",
            },
        ]
    )
    exp_df = pd.DataFrame(columns=["id", "expense_date", "category", "description", "amount"])

    sku_rows = compute_sku_profitability(sku_df, tx_df, exp_df)
    by_id = {r.sku_id: r for r in sku_rows}

    assert by_id["SKU-STAR"].classification == "Star"
    assert by_id["SKU-VOL"].classification == "Volume"
    assert by_id["SKU-BLEED"].classification == "Bleeder"
    assert by_id["SKU-BLEED"].gross_profit < 0
    assert "PAUSE REORDER" in by_id["SKU-BLEED"].reorder_recommendation

    alerts_resp = generate_alerts(sku_rows)
    alert_types = {(a.sku_id, a.alert_type, a.severity) for a in alerts_resp.alerts}
    assert ("SKU-BLEED", "LOSS_MAKING_SKU", "critical") in alert_types
    assert ("SKU-BLEED", "HIGH_RETURN_RATE", "critical") in alert_types

    bd = compute_breakdowns(sku_df, tx_df, exp_df)
    assert len(bd.by_category) == 3
    assert len(bd.by_month) == 1
    assert bd.by_month[0].month == "2026-11"
