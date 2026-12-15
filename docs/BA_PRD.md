# Business Analysis & Product Requirements Document (BA/PRD)

## 1. Problem Statement
Independent retail and neighborhood shop owners typically monitor daily register cash receipts as their primary health metric. Cash top-line hides four silent profit killers:
- **Cost of Goods Sold (COGS) creep** from wholesale supplier price increases.
- **Uncontrolled discount leakage** from end-of-day markdowns and ad-hoc promos.
- **Customer & supplier returns plus spoilage/wastage**, which erase both revenue and paid inventory cost.
- **Fixed and semi-fixed overhead** (rent, refrigeration electricity, part-time wages, freight) that turn seemingly profitable gross margins into razor-thin or negative net profit.

## 2. Target Personas
- **Shop Owner / Operator**: Needs an immediate Gross-to-Net P&L snapshot, fast entry of daily sales/returns/wastage/expenses, and clear "what do I fix today?" alerts.
- **BI / Business Analyst**: Needs SKU-level unit economics, category and monthly margin trend breakdowns, and downloadable CSV reports.

## 3. Functional Requirements
1. **Ledger Management**:
   - Register SKUs with wholesale `unit_cost`, retail `unit_price`, `stock_on_hand`, `reorder_point`, and `supplier_name`.
   - Record `sale`, `return` (with optional `restocked` flag), and `wastage` transactions with strict validation rejecting non-positive quantities, negative prices, or discounts exceeding gross line value.
   - Record operating expenses by category (`Rent`, `Utilities`, `Staff`, `Packaging`, `Delivery`, `Maintenance`).
2. **Profitability Analytics**:
   - Real-time Gross-to-Net waterfall summary.
   - SKU Profitability Leaderboard classifying every SKU into `Star`, `Volume`, or `Bleeder` with concrete pricing and reorder recommendations.
   - Category and Monthly P&L breakdowns.
3. **Automated Risk Alerts**:
   - `LOSS_MAKING_SKU` (`critical`), `LOW_MARGIN_SKU` (`warning`), `HIGH_RETURN_RATE` (`warning`/`critical`), `HIGH_DISCOUNT_LEAKAGE` (`warning`), `HIGH_WASTAGE` (`warning`), and `LOW_STOCK` (`info`).
