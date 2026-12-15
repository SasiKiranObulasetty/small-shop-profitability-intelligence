"""Pydantic v2 request and response schemas with strict domain validation."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

TransactionType = Literal["sale", "return", "wastage"]
SKUClassification = Literal["Star", "Volume", "Bleeder"]
AlertSeverity = Literal["critical", "warning", "info"]


class SKUCreate(BaseModel):
    """Payload to register a new SKU in the shop catalog."""

    sku_id: str = Field(..., min_length=2, max_length=32, description="Unique SKU code")
    name: str = Field(..., min_length=2, max_length=120)
    category: str = Field(..., min_length=2, max_length=60)
    unit_cost: float = Field(..., gt=0, description="Wholesale cost per unit")
    unit_price: float = Field(..., gt=0, description="List retail price per unit")
    stock_on_hand: int = Field(0, ge=0)
    reorder_point: int = Field(10, ge=0)
    supplier_name: str = Field("General Supplier", min_length=2, max_length=100)

    @field_validator("sku_id", "name", "category", "supplier_name")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class SKUResponse(SKUCreate):
    """Serialized SKU catalog record."""


class TransactionCreate(BaseModel):
    """Payload to record a sale, customer/supplier return, or wastage event."""

    tx_date: date
    tx_type: TransactionType
    sku_id: str = Field(..., min_length=2, max_length=32)
    quantity: int = Field(..., gt=0, description="Positive unit count")
    unit_price: Optional[float] = Field(
        None,
        ge=0,
        description="Unit selling/return price; defaults to catalog unit_price for sale/return, 0 for wastage",
    )
    discount_amount: float = Field(0.0, ge=0, description="Total line discount in currency")
    restocked: bool = Field(
        False,
        description="Whether a returned item is resalable and credited back to COGS/stock",
    )
    reason: str = Field("", max_length=200)

    @field_validator("sku_id", "reason")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_transaction_invariants(self) -> "TransactionCreate":
        if self.tx_type in ("sale", "return"):
            if self.unit_price is not None and self.unit_price <= 0:
                raise ValueError("unit_price must be greater than 0 for sales and returns")
        if self.tx_type == "wastage":
            if self.discount_amount > 0:
                raise ValueError("discount_amount must be 0 for wastage entries")
            if self.restocked:
                raise ValueError("wastage entries cannot be marked restocked")
        if self.tx_type == "return" and self.discount_amount > 0:
            raise ValueError("discount_amount must be 0 for return entries")
        if self.tx_type == "sale" and self.unit_price is not None:
            line_gross = self.quantity * self.unit_price
            if self.discount_amount > line_gross:
                raise ValueError("discount_amount cannot exceed gross line total")
        return self


class TransactionResponse(BaseModel):
    """Persisted transaction ledger record."""

    id: int
    tx_date: str
    tx_type: TransactionType
    sku_id: str
    sku_name: Optional[str] = None
    category: Optional[str] = None
    quantity: int
    unit_price: float
    unit_cost: float
    discount_amount: float
    restocked: bool
    reason: str
    created_at: str


class ExpenseCreate(BaseModel):
    """Payload to record an operating overhead expense."""

    expense_date: date
    category: str = Field(..., min_length=2, max_length=60)
    description: str = Field(..., min_length=2, max_length=200)
    amount: float = Field(..., gt=0)

    @field_validator("category", "description")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class ExpenseResponse(BaseModel):
    """Persisted operating expense record."""

    id: int
    expense_date: str
    category: str
    description: str
    amount: float
    created_at: str


class ProfitSummaryResponse(BaseModel):
    """Executive P&L waterfall KPIs."""

    gross_sales: float
    total_discounts: float
    discount_leakage_pct: float
    total_returns: float
    return_rate_pct: float
    net_revenue: float
    total_cogs: float
    wastage_cost: float
    gross_profit: float
    gross_margin_pct: float
    operating_expenses: float
    net_profit: float
    net_margin_pct: float
    units_sold: int
    units_returned: int
    units_wasted: int
    star_count: int
    volume_count: int
    bleeder_count: int
    alert_count: int


class SKUProfitabilityRow(BaseModel):
    """SKU-level profitability, classification, and action recommendations."""

    sku_id: str
    name: str
    category: str
    supplier_name: str
    unit_cost: float
    unit_price: float
    stock_on_hand: int
    reorder_point: int
    units_sold: int
    units_returned: int
    units_wasted: int
    gross_sales: float
    total_discounts: float
    discount_leakage_pct: float
    total_returns: float
    return_rate_pct: float
    net_revenue: float
    cogs: float
    wastage_cost: float
    gross_profit: float
    gross_margin_pct: float
    allocated_overhead: float
    estimated_net_profit: float
    classification: SKUClassification
    pricing_recommendation: str
    reorder_recommendation: str


class CategoryBreakdownRow(BaseModel):
    """Category-level P&L rollup."""

    category: str
    sku_count: int
    units_sold: int
    gross_sales: float
    total_discounts: float
    total_returns: float
    net_revenue: float
    cogs: float
    wastage_cost: float
    gross_profit: float
    gross_margin_pct: float


class MonthlyBreakdownRow(BaseModel):
    """Monthly gross-to-net P&L rollup."""

    month: str
    gross_sales: float
    total_discounts: float
    total_returns: float
    net_revenue: float
    cogs: float
    wastage_cost: float
    gross_profit: float
    gross_margin_pct: float
    operating_expenses: float
    net_profit: float
    net_margin_pct: float


class BreakdownResponse(BaseModel):
    """Combined category and monthly P&L breakdown."""

    by_category: list[CategoryBreakdownRow]
    by_month: list[MonthlyBreakdownRow]


class AlertItem(BaseModel):
    """Automated profitability or inventory risk alert."""

    alert_id: str
    severity: AlertSeverity
    alert_type: str
    sku_id: str
    sku_name: str
    category: str
    metric_value: float
    threshold: float
    message: str
    recommended_action: str


class AlertsResponse(BaseModel):
    """List of active automated SKU alerts."""

    total_alerts: int
    critical_count: int
    warning_count: int
    alerts: list[AlertItem]
