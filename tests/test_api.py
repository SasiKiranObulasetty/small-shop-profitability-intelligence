"""Integration, validation, and edge-case tests for FastAPI routes."""

from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient


def test_health_and_frontend_served(seeded_client: TestClient) -> None:
    health = seeded_client.get("/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["sku_count"] == 12
    assert payload["transaction_count"] > 0
    assert payload["expense_count"] > 0

    index = seeded_client.get("/")
    assert index.status_code == 200
    assert "Small Shop Profitability Intelligence" in index.text


def test_seeded_analytics_endpoints_consistency(seeded_client: TestClient) -> None:
    summary = seeded_client.get("/api/analytics/summary").json()
    skus = seeded_client.get("/api/analytics/skus").json()
    breakdown = seeded_client.get("/api/analytics/breakdown").json()
    alerts = seeded_client.get("/api/analytics/alerts").json()

    assert summary["gross_sales"] > summary["net_revenue"]
    assert summary["gross_profit"] > summary["net_profit"]
    assert summary["bleeder_count"] >= 1
    assert summary["star_count"] >= 1
    assert alerts["critical_count"] >= 1

    cat_gp_sum = round(sum(c["gross_profit"] for c in breakdown["by_category"]), 2)
    assert cat_gp_sum == pytest.approx(summary["gross_profit"], abs=0.05)

    sku_gp_sum = round(sum(s["gross_profit"] for s in skus), 2)
    assert sku_gp_sum == pytest.approx(summary["gross_profit"], abs=0.05)


def test_end_to_end_ledger_updates_pnl_and_stock(empty_client: TestClient) -> None:
    sku_resp = empty_client.post(
        "/api/skus",
        json={
            "sku_id": "SKU-901",
            "name": "Artisan Tea Tin",
            "category": "Beverages",
            "unit_cost": 4.00,
            "unit_price": 10.00,
            "stock_on_hand": 30,
            "reorder_point": 8,
            "supplier_name": "LeafHouse",
        },
    )
    assert sku_resp.status_code == 201

    sale_resp = empty_client.post(
        "/api/transactions",
        json={
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-901",
            "quantity": 10,
            "discount_amount": 10.00,
            "reason": "Launch discount",
        },
    )
    assert sale_resp.status_code == 201
    assert sale_resp.json()["unit_price"] == 10.00

    ret_resp = empty_client.post(
        "/api/transactions",
        json={
            "tx_date": "2026-12-02",
            "tx_type": "return",
            "sku_id": "SKU-901",
            "quantity": 1,
            "restocked": False,
            "reason": "Dented tin",
        },
    )
    assert ret_resp.status_code == 201

    waste_resp = empty_client.post(
        "/api/transactions",
        json={
            "tx_date": "2026-12-03",
            "tx_type": "wastage",
            "sku_id": "SKU-901",
            "quantity": 2,
            "reason": "Water damage",
        },
    )
    assert waste_resp.status_code == 201

    exp_resp = empty_client.post(
        "/api/expenses",
        json={
            "expense_date": "2026-12-01",
            "category": "Rent",
            "description": "Booth rent",
            "amount": 25.00,
        },
    )
    assert exp_resp.status_code == 201

    summary = empty_client.get("/api/analytics/summary").json()
    # Gross sales: 100.00; Discount: 10.00; Return: 10.00 -> Net rev: 80.00
    # COGS: 10 * 4 = 40.00; Wastage: 2 * 4 = 8.00 -> Gross profit: 32.00
    # Opex: 25.00 -> Net profit: 7.00
    assert summary["gross_sales"] == pytest.approx(100.00)
    assert summary["net_revenue"] == pytest.approx(80.00)
    assert summary["gross_profit"] == pytest.approx(32.00)
    assert summary["net_profit"] == pytest.approx(7.00)

    # Stock started at 30: -10 sold, -2 wasted, non-restocked return leaves stock unchanged -> 18
    skus = empty_client.get("/api/skus").json()
    assert skus[0]["stock_on_hand"] == 18


@pytest.mark.parametrize(
    "bad_payload",
    [
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": 0,
            "unit_price": 10.0,
        },
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": -4,
            "unit_price": 10.0,
        },
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": 2,
            "unit_price": -5.0,
        },
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": 2,
            "unit_price": 0.0,
        },
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": 2,
            "unit_price": 10.0,
            "discount_amount": -1.0,
        },
        {
            "tx_date": "2026-12-01",
            "tx_type": "sale",
            "sku_id": "SKU-101",
            "quantity": 2,
            "unit_price": 10.0,
            "discount_amount": 25.0,
        },
    ],
)
def test_reject_negative_price_qty_and_excess_discount(
    seeded_client: TestClient, bad_payload: dict
) -> None:
    resp = seeded_client.post("/api/transactions", json=bad_payload)
    assert resp.status_code == 422


def test_error_codes_for_missing_sku_duplicate_sku_and_invalid_expense(
    seeded_client: TestClient,
) -> None:
    missing_tx = seeded_client.post(
        "/api/transactions",
        json={
            "tx_date": "2026-12-05",
            "tx_type": "sale",
            "sku_id": "SKU-DOES-NOT-EXIST",
            "quantity": 1,
        },
    )
    assert missing_tx.status_code == 404

    dup_sku = seeded_client.post(
        "/api/skus",
        json={
            "sku_id": "SKU-101",
            "name": "Duplicate",
            "category": "Beverages",
            "unit_cost": 1.0,
            "unit_price": 2.0,
        },
    )
    assert dup_sku.status_code == 409

    bad_exp = seeded_client.post(
        "/api/expenses",
        json={
            "expense_date": "2026-12-05",
            "category": "Rent",
            "description": "Invalid zero rent",
            "amount": 0.0,
        },
    )
    assert bad_exp.status_code == 422


def test_filters_and_csv_export(seeded_client: TestClient) -> None:
    nov_summary = seeded_client.get(
        "/api/analytics/summary",
        params={"start_date": "2026-11-01", "end_date": "2026-11-30"},
    )
    assert nov_summary.status_code == 200
    bd = seeded_client.get(
        "/api/analytics/breakdown",
        params={"start_date": "2026-11-01", "end_date": "2026-11-30"},
    ).json()
    assert len(bd["by_month"]) == 1
    assert bd["by_month"][0]["month"] == "2026-11"
    assert bd["by_month"][0]["net_profit"] == pytest.approx(nov_summary.json()["net_profit"])

    csv_resp = seeded_client.get("/api/analytics/export/skus.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 12
    assert {"sku_id", "classification", "gross_profit", "pricing_recommendation"}.issubset(
        rows[0].keys()
    )
