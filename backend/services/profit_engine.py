"""Pandas-based Gross-to-Net profit engine, SKU classifier, and alert generator."""

from __future__ import annotations

import pandas as pd

from backend.models import (
    AlertItem,
    AlertsResponse,
    BreakdownResponse,
    CategoryBreakdownRow,
    MonthlyBreakdownRow,
    ProfitSummaryResponse,
    SKUClassification,
    SKUProfitabilityRow,
)


def _safe_pct(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 2)


def _prepare_tx_metrics(tx_df: pd.DataFrame) -> pd.DataFrame:
    """Attach line-level financial decomposition columns to transactions DataFrame."""
    if tx_df.empty:
        return pd.DataFrame(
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
                "month",
                "units_sold",
                "units_returned",
                "units_wasted",
                "gross_sales",
                "discounts",
                "returns_value",
                "cogs",
                "wastage_cost",
            ]
        )

    df = tx_df.copy()
    is_sale = df["tx_type"] == "sale"
    is_return = df["tx_type"] == "return"
    is_wastage = df["tx_type"] == "wastage"
    is_restocked = df["restocked"] == 1

    df["month"] = df["tx_date"].astype(str).str.slice(0, 7)
    df["units_sold"] = df["quantity"].where(is_sale, 0)
    df["units_returned"] = df["quantity"].where(is_return, 0)
    df["units_wasted"] = df["quantity"].where(is_wastage, 0)

    df["gross_sales"] = (df["quantity"] * df["unit_price"]).where(is_sale, 0.0)
    df["discounts"] = df["discount_amount"].where(is_sale, 0.0)
    df["returns_value"] = (df["quantity"] * df["unit_price"]).where(is_return, 0.0)

    sale_cogs = (df["quantity"] * df["unit_cost"]).where(is_sale, 0.0)
    restocked_credit = (df["quantity"] * df["unit_cost"]).where(
        is_return & is_restocked, 0.0
    )
    df["cogs"] = sale_cogs - restocked_credit
    df["wastage_cost"] = (df["quantity"] * df["unit_cost"]).where(is_wastage, 0.0)
    return df


def _recommend_pricing(
    classification: SKUClassification,
    gross_margin_pct: float,
    discount_leakage_pct: float,
    return_rate_pct: float,
    wastage_cost: float,
    gross_sales: float,
) -> str:
    if classification == "Bleeder":
        if discount_leakage_pct > 15.0:
            return "Cap markdowns below 10% and stop late-day ad-hoc discounting"
        if return_rate_pct > 15.0 or (gross_sales > 0 and wastage_cost > 0.10 * gross_sales):
            return "Audit supplier batch quality & tighten daily stock rotation"
        if gross_margin_pct < 10.0:
            return "Raise retail price by 8–15% or renegotiate wholesale unit cost"
        return "Review unit economics and eliminate margin leakage"
    if classification == "Star":
        if gross_margin_pct >= 45.0:
            return "Maintain premium pricing; feature at counter / eye-level"
        return "Protect margin; pair in high-margin cross-sell bundles"
    return "Test +3–5% selective price lift or multi-unit value bundle"


def _recommend_reorder(
    classification: SKUClassification,
    gross_profit: float,
    stock_on_hand: int,
    reorder_point: int,
) -> str:
    if classification == "Bleeder" and gross_profit <= 0:
        return "PAUSE REORDER — fix negative unit profit before restocking"
    if stock_on_hand <= reorder_point:
        return f"REORDER NOW (stock {stock_on_hand} <= reorder point {reorder_point})"
    if stock_on_hand <= int(reorder_point * 1.5):
        return "MONITOR — approaching reorder threshold"
    return "HEALTHY STOCK"


def compute_sku_profitability(
    sku_df: pd.DataFrame, tx_df: pd.DataFrame, exp_df: pd.DataFrame
) -> list[SKUProfitabilityRow]:
    """Compute SKU-level Gross-to-Net economics, classification, and recommendations."""
    if sku_df.empty:
        return []

    m_df = _prepare_tx_metrics(tx_df)
    if m_df.empty:
        agg = pd.DataFrame(
            columns=[
                "sku_id",
                "units_sold",
                "units_returned",
                "units_wasted",
                "gross_sales",
                "total_discounts",
                "total_returns",
                "cogs",
                "wastage_cost",
            ]
        )
    else:
        agg = (
            m_df.groupby("sku_id", as_index=False)
            .agg(
                units_sold=("units_sold", "sum"),
                units_returned=("units_returned", "sum"),
                units_wasted=("units_wasted", "sum"),
                gross_sales=("gross_sales", "sum"),
                total_discounts=("discounts", "sum"),
                total_returns=("returns_value", "sum"),
                cogs=("cogs", "sum"),
                wastage_cost=("wastage_cost", "sum"),
            )
        )

    merged = sku_df.merge(agg, on="sku_id", how="left").fillna(
        {
            "units_sold": 0,
            "units_returned": 0,
            "units_wasted": 0,
            "gross_sales": 0.0,
            "total_discounts": 0.0,
            "total_returns": 0.0,
            "cogs": 0.0,
            "wastage_cost": 0.0,
        }
    )

    merged["net_revenue"] = (
        merged["gross_sales"] - merged["total_discounts"] - merged["total_returns"]
    )
    merged["gross_profit"] = (
        merged["net_revenue"] - merged["cogs"] - merged["wastage_cost"]
    )

    total_expenses = float(exp_df["amount"].sum()) if not exp_df.empty else 0.0
    total_gross_sales = float(merged["gross_sales"].sum())

    if total_expenses > 0 and total_gross_sales > 0:
        merged["allocated_overhead"] = total_expenses * (
            merged["gross_sales"] / total_gross_sales
        )
    elif total_expenses > 0 and len(merged) > 0:
        merged["allocated_overhead"] = total_expenses / len(merged)
    else:
        merged["allocated_overhead"] = 0.0

    merged["estimated_net_profit"] = (
        merged["gross_profit"] - merged["allocated_overhead"]
    )

    active_mask = (
        merged["units_sold"] + merged["units_returned"] + merged["units_wasted"]
    ) > 0
    sold_rows = merged.loc[merged["units_sold"] > 0, "gross_profit"]
    median_gp = float(sold_rows.median()) if not sold_rows.empty else 0.0

    rows: list[SKUProfitabilityRow] = []
    for _, r in merged.iterrows():
        units_sold = int(r["units_sold"])
        units_returned = int(r["units_returned"])
        units_wasted = int(r["units_wasted"])
        gross_sales = round(float(r["gross_sales"]), 2)
        total_discounts = round(float(r["total_discounts"]), 2)
        total_returns = round(float(r["total_returns"]), 2)
        net_revenue = round(float(r["net_revenue"]), 2)
        cogs = round(float(r["cogs"]), 2)
        wastage_cost = round(float(r["wastage_cost"]), 2)
        gross_profit = round(float(r["gross_profit"]), 2)
        allocated_overhead = round(float(r["allocated_overhead"]), 2)
        estimated_net_profit = round(float(r["estimated_net_profit"]), 2)

        discount_leakage_pct = _safe_pct(total_discounts, gross_sales)
        if units_sold > 0:
            return_rate_pct = _safe_pct(units_returned, units_sold)
        elif units_returned > 0:
            return_rate_pct = 100.0
        else:
            return_rate_pct = 0.0
        gross_margin_pct = _safe_pct(gross_profit, net_revenue)

        has_activity = (units_sold + units_returned + units_wasted) > 0
        if has_activity and (
            gross_profit <= 0
            or gross_margin_pct < 12.0
            or return_rate_pct > 15.0
            or discount_leakage_pct > 20.0
        ):
            classification: SKUClassification = "Bleeder"
        elif (
            has_activity
            and gross_margin_pct >= 28.0
            and gross_profit >= max(median_gp, 0.01)
        ):
            classification = "Star"
        else:
            classification = "Volume"

        pricing_rec = _recommend_pricing(
            classification=classification,
            gross_margin_pct=gross_margin_pct,
            discount_leakage_pct=discount_leakage_pct,
            return_rate_pct=return_rate_pct,
            wastage_cost=wastage_cost,
            gross_sales=gross_sales,
        )
        reorder_rec = _recommend_reorder(
            classification=classification,
            gross_profit=gross_profit,
            stock_on_hand=int(r["stock_on_hand"]),
            reorder_point=int(r["reorder_point"]),
        )

        rows.append(
            SKUProfitabilityRow(
                sku_id=str(r["sku_id"]),
                name=str(r["name"]),
                category=str(r["category"]),
                supplier_name=str(r["supplier_name"]),
                unit_cost=round(float(r["unit_cost"]), 2),
                unit_price=round(float(r["unit_price"]), 2),
                stock_on_hand=int(r["stock_on_hand"]),
                reorder_point=int(r["reorder_point"]),
                units_sold=units_sold,
                units_returned=units_returned,
                units_wasted=units_wasted,
                gross_sales=gross_sales,
                total_discounts=total_discounts,
                discount_leakage_pct=discount_leakage_pct,
                total_returns=total_returns,
                return_rate_pct=return_rate_pct,
                net_revenue=net_revenue,
                cogs=cogs,
                wastage_cost=wastage_cost,
                gross_profit=gross_profit,
                gross_margin_pct=gross_margin_pct,
                allocated_overhead=allocated_overhead,
                estimated_net_profit=estimated_net_profit,
                classification=classification,
                pricing_recommendation=pricing_rec,
                reorder_recommendation=reorder_rec,
            )
        )

    rows.sort(key=lambda item: item.gross_profit, reverse=True)
    return rows


def generate_alerts(sku_rows: list[SKUProfitabilityRow]) -> AlertsResponse:
    """Evaluate automated risk rules across all SKU profitability profiles."""
    alerts: list[AlertItem] = []

    for sku in sku_rows:
        has_activity = (sku.units_sold + sku.units_returned + sku.units_wasted) > 0

        if has_activity and sku.gross_profit < 0:
            alerts.append(
                AlertItem(
                    alert_id=f"LOSS-{sku.sku_id}",
                    severity="critical",
                    alert_type="LOSS_MAKING_SKU",
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    category=sku.category,
                    metric_value=sku.gross_profit,
                    threshold=0.0,
                    message=(
                        f"{sku.name} is loss-making "
                        f"(Gross Profit ${sku.gross_profit:.2f}, "
                        f"Est. Net ${sku.estimated_net_profit:.2f})."
                    ),
                    recommended_action=sku.pricing_recommendation,
                )
            )
        elif has_activity and sku.net_revenue > 0 and sku.gross_margin_pct < 12.0:
            alerts.append(
                AlertItem(
                    alert_id=f"LOWM-{sku.sku_id}",
                    severity="warning",
                    alert_type="LOW_MARGIN_SKU",
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    category=sku.category,
                    metric_value=sku.gross_margin_pct,
                    threshold=12.0,
                    message=(
                        f"{sku.name} gross margin is {sku.gross_margin_pct:.1f}% "
                        f"(below 12.0% threshold)."
                    ),
                    recommended_action=sku.pricing_recommendation,
                )
            )

        if sku.return_rate_pct > 10.0:
            severity = "critical" if sku.return_rate_pct > 20.0 else "warning"
            alerts.append(
                AlertItem(
                    alert_id=f"RET-{sku.sku_id}",
                    severity=severity,
                    alert_type="HIGH_RETURN_RATE",
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    category=sku.category,
                    metric_value=sku.return_rate_pct,
                    threshold=10.0,
                    message=(
                        f"{sku.name} return rate reached {sku.return_rate_pct:.1f}% "
                        f"({sku.units_returned} returned vs {sku.units_sold} sold)."
                    ),
                    recommended_action=(
                        "Inspect supplier batch quality and pause defective lot."
                    ),
                )
            )

        if sku.discount_leakage_pct > 15.0:
            alerts.append(
                AlertItem(
                    alert_id=f"DISC-{sku.sku_id}",
                    severity="warning",
                    alert_type="HIGH_DISCOUNT_LEAKAGE",
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    category=sku.category,
                    metric_value=sku.discount_leakage_pct,
                    threshold=15.0,
                    message=(
                        f"{sku.name} lost {sku.discount_leakage_pct:.1f}% of gross sales "
                        f"(${sku.total_discounts:.2f}) to discounts."
                    ),
                    recommended_action=(
                        "Cap markdowns below 10% and tighten batch order size."
                    ),
                )
            )

        if sku.wastage_cost > 0 and sku.cogs > 0:
            wastage_ratio = _safe_pct(sku.wastage_cost, sku.cogs)
            if wastage_ratio > 10.0:
                alerts.append(
                    AlertItem(
                        alert_id=f"WAST-{sku.sku_id}",
                        severity="warning",
                        alert_type="HIGH_WASTAGE",
                        sku_id=sku.sku_id,
                        sku_name=sku.name,
                        category=sku.category,
                        metric_value=wastage_ratio,
                        threshold=10.0,
                        message=(
                            f"{sku.name} wastage cost (${sku.wastage_cost:.2f}) is "
                            f"{wastage_ratio:.1f}% of sold COGS."
                        ),
                        recommended_action=(
                            "Reduce order quantity per delivery and improve FIFO rotation."
                        ),
                    )
                )

        if sku.stock_on_hand <= sku.reorder_point and not (
            sku.classification == "Bleeder" and sku.gross_profit <= 0
        ):
            alerts.append(
                AlertItem(
                    alert_id=f"STK-{sku.sku_id}",
                    severity="info",
                    alert_type="LOW_STOCK",
                    sku_id=sku.sku_id,
                    sku_name=sku.name,
                    category=sku.category,
                    metric_value=float(sku.stock_on_hand),
                    threshold=float(sku.reorder_point),
                    message=(
                        f"{sku.name} stock ({sku.stock_on_hand}) is at or below "
                        f"reorder point ({sku.reorder_point})."
                    ),
                    recommended_action=sku.reorder_recommendation,
                )
            )

    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: (severity_rank[a.severity], a.sku_id))

    critical_count = sum(1 for a in alerts if a.severity == "critical")
    warning_count = sum(1 for a in alerts if a.severity == "warning")
    return AlertsResponse(
        total_alerts=len(alerts),
        critical_count=critical_count,
        warning_count=warning_count,
        alerts=alerts,
    )


def compute_profit_summary(
    sku_df: pd.DataFrame, tx_df: pd.DataFrame, exp_df: pd.DataFrame
) -> ProfitSummaryResponse:
    """Compute top-level Gross-to-Net P&L waterfall KPIs."""
    m_df = _prepare_tx_metrics(tx_df)

    gross_sales = round(float(m_df["gross_sales"].sum()), 2) if not m_df.empty else 0.0
    total_discounts = round(float(m_df["discounts"].sum()), 2) if not m_df.empty else 0.0
    total_returns = round(float(m_df["returns_value"].sum()), 2) if not m_df.empty else 0.0
    net_revenue = round(gross_sales - total_discounts - total_returns, 2)
    total_cogs = round(float(m_df["cogs"].sum()), 2) if not m_df.empty else 0.0
    wastage_cost = round(float(m_df["wastage_cost"].sum()), 2) if not m_df.empty else 0.0
    gross_profit = round(net_revenue - total_cogs - wastage_cost, 2)

    operating_expenses = (
        round(float(exp_df["amount"].sum()), 2) if not exp_df.empty else 0.0
    )
    net_profit = round(gross_profit - operating_expenses, 2)

    units_sold = int(m_df["units_sold"].sum()) if not m_df.empty else 0
    units_returned = int(m_df["units_returned"].sum()) if not m_df.empty else 0
    units_wasted = int(m_df["units_wasted"].sum()) if not m_df.empty else 0

    discount_leakage_pct = _safe_pct(total_discounts, gross_sales)
    if units_sold > 0:
        return_rate_pct = _safe_pct(units_returned, units_sold)
    elif units_returned > 0:
        return_rate_pct = 100.0
    else:
        return_rate_pct = 0.0

    gross_margin_pct = _safe_pct(gross_profit, net_revenue)
    net_margin_pct = _safe_pct(net_profit, net_revenue)

    sku_rows = compute_sku_profitability(sku_df, tx_df, exp_df)
    alerts_resp = generate_alerts(sku_rows)

    return ProfitSummaryResponse(
        gross_sales=gross_sales,
        total_discounts=total_discounts,
        discount_leakage_pct=discount_leakage_pct,
        total_returns=total_returns,
        return_rate_pct=return_rate_pct,
        net_revenue=net_revenue,
        total_cogs=total_cogs,
        wastage_cost=wastage_cost,
        gross_profit=gross_profit,
        gross_margin_pct=gross_margin_pct,
        operating_expenses=operating_expenses,
        net_profit=net_profit,
        net_margin_pct=net_margin_pct,
        units_sold=units_sold,
        units_returned=units_returned,
        units_wasted=units_wasted,
        star_count=sum(1 for s in sku_rows if s.classification == "Star"),
        volume_count=sum(1 for s in sku_rows if s.classification == "Volume"),
        bleeder_count=sum(1 for s in sku_rows if s.classification == "Bleeder"),
        alert_count=alerts_resp.total_alerts,
    )


def compute_breakdowns(
    sku_df: pd.DataFrame, tx_df: pd.DataFrame, exp_df: pd.DataFrame
) -> BreakdownResponse:
    """Compute margin breakdown by product category and by calendar month."""
    m_df = _prepare_tx_metrics(tx_df)

    # Category breakdown
    by_category: list[CategoryBreakdownRow] = []
    if not sku_df.empty:
        cat_counts = (
            sku_df.groupby("category", as_index=False)["sku_id"]
            .count()
            .rename(columns={"sku_id": "sku_count"})
        )
        if m_df.empty:
            cat_agg = pd.DataFrame(
                columns=[
                    "category",
                    "units_sold",
                    "gross_sales",
                    "total_discounts",
                    "total_returns",
                    "cogs",
                    "wastage_cost",
                ]
            )
        else:
            cat_agg = (
                m_df.groupby("category", as_index=False)
                .agg(
                    units_sold=("units_sold", "sum"),
                    gross_sales=("gross_sales", "sum"),
                    total_discounts=("discounts", "sum"),
                    total_returns=("returns_value", "sum"),
                    cogs=("cogs", "sum"),
                    wastage_cost=("wastage_cost", "sum"),
                )
            )
        cat_merged = cat_counts.merge(cat_agg, on="category", how="left").fillna(0.0)
        for _, r in cat_merged.iterrows():
            gs = round(float(r["gross_sales"]), 2)
            td = round(float(r["total_discounts"]), 2)
            tr = round(float(r["total_returns"]), 2)
            nr = round(gs - td - tr, 2)
            cg = round(float(r["cogs"]), 2)
            wc = round(float(r["wastage_cost"]), 2)
            gp = round(nr - cg - wc, 2)
            by_category.append(
                CategoryBreakdownRow(
                    category=str(r["category"]),
                    sku_count=int(r["sku_count"]),
                    units_sold=int(r["units_sold"]),
                    gross_sales=gs,
                    total_discounts=td,
                    total_returns=tr,
                    net_revenue=nr,
                    cogs=cg,
                    wastage_cost=wc,
                    gross_profit=gp,
                    gross_margin_pct=_safe_pct(gp, nr),
                )
            )
        by_category.sort(key=lambda item: item.gross_profit, reverse=True)

    # Monthly breakdown
    if m_df.empty:
        tx_monthly = pd.DataFrame(
            columns=[
                "month",
                "gross_sales",
                "total_discounts",
                "total_returns",
                "cogs",
                "wastage_cost",
            ]
        )
    else:
        tx_monthly = (
            m_df.groupby("month", as_index=False)
            .agg(
                gross_sales=("gross_sales", "sum"),
                total_discounts=("discounts", "sum"),
                total_returns=("returns_value", "sum"),
                cogs=("cogs", "sum"),
                wastage_cost=("wastage_cost", "sum"),
            )
        )

    if exp_df.empty:
        exp_monthly = pd.DataFrame(columns=["month", "operating_expenses"])
    else:
        exp_copy = exp_df.copy()
        exp_copy["month"] = exp_copy["expense_date"].astype(str).str.slice(0, 7)
        exp_monthly = (
            exp_copy.groupby("month", as_index=False)["amount"]
            .sum()
            .rename(columns={"amount": "operating_expenses"})
        )

    monthly_merged = tx_monthly.merge(exp_monthly, on="month", how="outer").fillna(0.0)
    by_month: list[MonthlyBreakdownRow] = []
    if not monthly_merged.empty:
        monthly_merged = monthly_merged.sort_values("month")
        for _, r in monthly_merged.iterrows():
            gs = round(float(r["gross_sales"]), 2)
            td = round(float(r["total_discounts"]), 2)
            tr = round(float(r["total_returns"]), 2)
            nr = round(gs - td - tr, 2)
            cg = round(float(r["cogs"]), 2)
            wc = round(float(r["wastage_cost"]), 2)
            gp = round(nr - cg - wc, 2)
            opex = round(float(r["operating_expenses"]), 2)
            np_val = round(gp - opex, 2)
            by_month.append(
                MonthlyBreakdownRow(
                    month=str(r["month"]),
                    gross_sales=gs,
                    total_discounts=td,
                    total_returns=tr,
                    net_revenue=nr,
                    cogs=cg,
                    wastage_cost=wc,
                    gross_profit=gp,
                    gross_margin_pct=_safe_pct(gp, nr),
                    operating_expenses=opex,
                    net_profit=np_val,
                    net_margin_pct=_safe_pct(np_val, nr),
                )
            )

    return BreakdownResponse(by_category=by_category, by_month=by_month)
