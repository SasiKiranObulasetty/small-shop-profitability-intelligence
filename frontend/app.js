/* Small Shop Profitability Intelligence Frontend Controller */

const state = {
  skus: [],
  skuRows: [],
  filters: {
    start_date: "",
    end_date: "",
    category: "",
  },
};

const fmtCurrency = (val) => {
  const num = Number(val || 0);
  const sign = num < 0 ? "-" : "";
  return `${sign}$${Math.abs(num).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
};

const fmtPct = (val) => `${Number(val || 0).toFixed(1)}%`;

function escapeHtml(raw) {
  const div = document.createElement("div");
  div.textContent = String(raw ?? "");
  return div.innerHTML;
}

function buildQuery(extra = {}) {
  const params = new URLSearchParams();
  if (state.filters.start_date) params.set("start_date", state.filters.start_date);
  if (state.filters.end_date) params.set("end_date", state.filters.end_date);
  if (state.filters.category) params.set("category", state.filters.category);
  Object.entries(extra).forEach(([k, v]) => {
    if (v) params.set(k, v);
  });
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join("; ")
      : data.detail || `Request failed (${resp.status})`;
    throw new Error(detail);
  }
  return data;
}

function populateSkuControls() {
  const categorySelect = document.getElementById("filterCategory");
  const currentCat = categorySelect.value;
  const categories = [...new Set(state.skus.map((s) => s.category))].sort();
  categorySelect.innerHTML =
    '<option value="">All Categories</option>' +
    categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  categorySelect.value = currentCat;

  const txSku = document.getElementById("txSku");
  const currentSku = txSku.value;
  txSku.innerHTML = state.skus
    .map(
      (s) =>
        `<option value="${escapeHtml(s.sku_id)}">${escapeHtml(s.sku_id)} — ${escapeHtml(
          s.name
        )} ($${Number(s.unit_price).toFixed(2)})</option>`
    )
    .join("");
  if (currentSku && state.skus.some((s) => s.sku_id === currentSku)) {
    txSku.value = currentSku;
  }
  syncTxUnitPriceDefault();
}

function syncTxUnitPriceDefault() {
  const txType = document.getElementById("txType").value;
  const skuId = document.getElementById("txSku").value;
  const sku = state.skus.find((s) => s.sku_id === skuId);
  const priceInput = document.getElementById("txUnitPrice");
  const priceField = document.getElementById("txPriceField");
  const discountField = document.getElementById("txDiscountField");
  const restockedField = document.getElementById("txRestockedField");

  if (txType === "wastage") {
    priceField.classList.add("hidden");
    discountField.classList.add("hidden");
    restockedField.classList.add("hidden");
    priceInput.value = "0.00";
    document.getElementById("txDiscount").value = "0.00";
  } else if (txType === "return") {
    priceField.classList.remove("hidden");
    discountField.classList.add("hidden");
    restockedField.classList.remove("hidden");
    document.getElementById("txDiscount").value = "0.00";
    if (sku) priceInput.value = Number(sku.unit_price).toFixed(2);
  } else {
    priceField.classList.remove("hidden");
    discountField.classList.remove("hidden");
    restockedField.classList.add("hidden");
    if (sku) priceInput.value = Number(sku.unit_price).toFixed(2);
  }
}

function renderSummary(summary) {
  document.getElementById("kpiGrossSales").textContent = fmtCurrency(summary.gross_sales);
  document.getElementById("kpiUnitsSold").textContent = `${summary.units_sold} sold • ${summary.units_returned} ret • ${summary.units_wasted} wasted`;
  document.getElementById("kpiNetRevenue").textContent = fmtCurrency(summary.net_revenue);
  document.getElementById(
    "kpiLeakage"
  ).textContent = `Discount leakage ${fmtPct(summary.discount_leakage_pct)} • Return rate ${fmtPct(
    summary.return_rate_pct
  )}`;
  document.getElementById("kpiGrossProfit").textContent = fmtCurrency(summary.gross_profit);
  document.getElementById("kpiGrossMargin").textContent = `Gross Margin: ${fmtPct(
    summary.gross_margin_pct
  )}`;
  document.getElementById("kpiOpex").textContent = fmtCurrency(summary.operating_expenses);
  document.getElementById("kpiWastageSub").textContent = `Wastage cost: ${fmtCurrency(
    summary.wastage_cost
  )}`;
  document.getElementById("kpiNetProfit").textContent = fmtCurrency(summary.net_profit);
  document.getElementById("kpiNetMargin").textContent = `Net Margin: ${fmtPct(
    summary.net_margin_pct
  )}`;
  document.getElementById("kpiAlerts").textContent = String(summary.alert_count);
  document.getElementById(
    "kpiBleederSub"
  ).textContent = `${summary.bleeder_count} Bleeder SKUs flagged`;

  const netCard = document.getElementById("kpiNetProfitCard");
  netCard.classList.toggle("negative", summary.net_profit < 0);

  document.getElementById("pillStars").textContent = String(summary.star_count);
  document.getElementById("pillVolume").textContent = String(summary.volume_count);
  document.getElementById("pillBleeders").textContent = String(summary.bleeder_count);

  renderWaterfall(summary);
}

function renderWaterfall(s) {
  const base = Math.max(s.gross_sales, 1);
  const steps = [
    { label: "Gross Sales", value: s.gross_sales, cls: "wf-positive" },
    { label: "− Discounts", value: -s.total_discounts, cls: "wf-deduction" },
    { label: "− Returns", value: -s.total_returns, cls: "wf-deduction" },
    { label: "= Net Revenue", value: s.net_revenue, cls: "wf-positive" },
    { label: "− COGS", value: -s.total_cogs, cls: "wf-cost" },
    { label: "− Wastage Loss", value: -s.wastage_cost, cls: "wf-loss" },
    { label: "= Gross Profit", value: s.gross_profit, cls: s.gross_profit >= 0 ? "wf-positive" : "wf-loss" },
    { label: "− Overhead (Rent/Util)", value: -s.operating_expenses, cls: "wf-cost" },
    { label: "= True Net Profit", value: s.net_profit, cls: s.net_profit >= 0 ? "wf-positive" : "wf-loss" },
  ];

  const html = steps
    .map((step) => {
      const pct = Math.min(100, Math.max(0, (Math.abs(step.value) / base) * 100));
      return `
        <div class="wf-row">
          <span>${escapeHtml(step.label)}</span>
          <div class="wf-track">
            <div class="wf-fill ${step.cls}" style="width:${pct.toFixed(1)}%"></div>
          </div>
          <span class="wf-amount ${step.value < 0 ? "text-neg" : ""}">${fmtCurrency(step.value)}</span>
        </div>
      `;
    })
    .join("");
  document.getElementById("waterfallContainer").innerHTML = html;
}

function renderAlerts(alertsResp) {
  document.getElementById(
    "criticalAlertsBadge"
  ).textContent = `${alertsResp.critical_count} Critical`;

  const container = document.getElementById("alertsList");
  if (!alertsResp.alerts.length) {
    container.innerHTML =
      '<p class="section-desc">No profitability or inventory alerts triggered for this filter window.</p>';
    return;
  }

  container.innerHTML = alertsResp.alerts
    .map(
      (a) => `
      <div class="alert-item severity-${escapeHtml(a.severity)}">
        <div class="alert-top">
          <strong>${escapeHtml(a.sku_id)} &bull; ${escapeHtml(a.category)}</strong>
          <span class="badge badge-${escapeHtml(a.severity)}">${escapeHtml(a.alert_type)}</span>
        </div>
        <p class="alert-msg">${escapeHtml(a.message)}</p>
        <p class="alert-action">Action: ${escapeHtml(a.recommended_action)}</p>
      </div>
    `
    )
    .join("");
}

function renderBreakdowns(bd) {
  const maxCatGp = Math.max(
    1,
    ...bd.by_category.map((c) => Math.abs(c.gross_profit))
  );
  document.getElementById("categoryBars").innerHTML = bd.by_category
    .map((c) => {
      const width = Math.min(100, (Math.abs(c.gross_profit) / maxCatGp) * 100);
      const cls = c.gross_profit >= 0 ? "wf-positive" : "wf-loss";
      return `
        <div class="mini-bar-row">
          <span>${escapeHtml(c.category)}</span>
          <div class="wf-track"><div class="wf-fill ${cls}" style="width:${width.toFixed(1)}%"></div></div>
          <span class="wf-amount">${fmtCurrency(c.gross_profit)}</span>
        </div>
      `;
    })
    .join("");

  document.getElementById("categoryTableBody").innerHTML = bd.by_category
    .map(
      (c) => `
      <tr>
        <td><strong>${escapeHtml(c.category)}</strong><span class="sub-cell">${c.sku_count} SKUs &bull; ${c.units_sold} sold</span></td>
        <td class="num">${fmtCurrency(c.net_revenue)}</td>
        <td class="num">${fmtCurrency(c.cogs + c.wastage_cost)}</td>
        <td class="num ${c.gross_profit < 0 ? "text-neg" : "text-pos"}">${fmtCurrency(c.gross_profit)}</td>
        <td class="num">${fmtPct(c.gross_margin_pct)}</td>
      </tr>
    `
    )
    .join("");

  const maxMoRev = Math.max(1, ...bd.by_month.map((m) => Math.abs(m.net_revenue)));
  document.getElementById("monthBars").innerHTML = bd.by_month
    .map((m) => {
      const width = Math.min(100, (Math.abs(m.net_profit) / maxMoRev) * 100);
      const cls = m.net_profit >= 0 ? "wf-positive" : "wf-loss";
      return `
        <div class="mini-bar-row">
          <span>${escapeHtml(m.month)}</span>
          <div class="wf-track"><div class="wf-fill ${cls}" style="width:${width.toFixed(1)}%"></div></div>
          <span class="wf-amount">${fmtCurrency(m.net_profit)}</span>
        </div>
      `;
    })
    .join("");

  document.getElementById("monthTableBody").innerHTML = bd.by_month
    .map(
      (m) => `
      <tr>
        <td><strong>${escapeHtml(m.month)}</strong></td>
        <td class="num">${fmtCurrency(m.net_revenue)}</td>
        <td class="num">${fmtCurrency(m.gross_profit)}</td>
        <td class="num">${fmtCurrency(m.operating_expenses)}</td>
        <td class="num ${m.net_profit < 0 ? "text-neg" : "text-pos"}">${fmtCurrency(m.net_profit)}</td>
        <td class="num">${fmtPct(m.net_margin_pct)}</td>
      </tr>
    `
    )
    .join("");
}

function renderSkuLeaderboard() {
  const query = document.getElementById("skuSearchInput").value.trim().toLowerCase();
  const clsFilter = document.getElementById("skuClassFilter").value;

  const filtered = state.skuRows.filter((row) => {
    if (clsFilter && row.classification !== clsFilter) return false;
    if (
      query &&
      !row.sku_id.toLowerCase().includes(query) &&
      !row.name.toLowerCase().includes(query) &&
      !row.supplier_name.toLowerCase().includes(query)
    ) {
      return false;
    }
    return true;
  });

  const body = document.getElementById("skuTableBody");
  if (!filtered.length) {
    body.innerHTML = '<tr><td colspan="10">No matching SKUs found.</td></tr>';
    return;
  }

  body.innerHTML = filtered
    .map((r) => {
      const badgeCls = `badge-${r.classification.toLowerCase()}`;
      return `
        <tr>
          <td>
            <strong>${escapeHtml(r.name)}</strong>
            <span class="sub-cell">${escapeHtml(r.sku_id)} &bull; ${escapeHtml(r.category)} &bull; Stock: ${r.stock_on_hand}</span>
          </td>
          <td><span class="badge ${badgeCls}">${escapeHtml(r.classification)}</span></td>
          <td class="num">${r.units_sold} / ${r.units_returned} / ${r.units_wasted}</td>
          <td class="num">${fmtCurrency(r.net_revenue)}</td>
          <td class="num">${fmtPct(r.discount_leakage_pct)}</td>
          <td class="num">${fmtPct(r.return_rate_pct)}</td>
          <td class="num ${r.gross_profit < 0 ? "text-neg" : "text-pos"}">${fmtCurrency(r.gross_profit)}</td>
          <td class="num">${fmtPct(r.gross_margin_pct)}</td>
          <td class="num ${r.estimated_net_profit < 0 ? "text-neg" : ""}">${fmtCurrency(r.estimated_net_profit)}</td>
          <td>
            <strong>${escapeHtml(r.pricing_recommendation)}</strong>
            <span class="sub-cell">${escapeHtml(r.reorder_recommendation)}</span>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderRecentLedgers(txs, exps) {
  document.getElementById("txHistoryBody").innerHTML = txs
    .slice(0, 25)
    .map(
      (t) => `
      <tr>
        <td>${escapeHtml(t.tx_date)}</td>
        <td><span class="badge ${
          t.tx_type === "sale"
            ? "badge-star"
            : t.tx_type === "return"
            ? "badge-warning"
            : "badge-bleeder"
        }">${escapeHtml(t.tx_type)}</span></td>
        <td><strong>${escapeHtml(t.sku_id)}</strong> ${escapeHtml(t.sku_name || "")}</td>
        <td class="num">${t.quantity}</td>
        <td class="num">${fmtCurrency(t.unit_price)}</td>
        <td class="num">${fmtCurrency(t.discount_amount)}</td>
        <td>${escapeHtml(t.reason || "—")}</td>
      </tr>
    `
    )
    .join("");

  document.getElementById("expHistoryBody").innerHTML = exps
    .slice(0, 25)
    .map(
      (e) => `
      <tr>
        <td>${escapeHtml(e.expense_date)}</td>
        <td><strong>${escapeHtml(e.category)}</strong></td>
        <td>${escapeHtml(e.description)}</td>
        <td class="num">${fmtCurrency(e.amount)}</td>
      </tr>
    `
    )
    .join("");
}

async function refreshDashboard() {
  const qs = buildQuery();
  document.getElementById("exportCsvBtn").href = `/api/analytics/export/skus.csv${qs}`;

  const [skus, summary, skuRows, breakdown, alerts, txs, exps] = await Promise.all([
    apiFetch("/api/skus"),
    apiFetch(`/api/analytics/summary${qs}`),
    apiFetch(`/api/analytics/skus${qs}`),
    apiFetch(`/api/analytics/breakdown${qs}`),
    apiFetch(`/api/analytics/alerts${qs}`),
    apiFetch(`/api/transactions${buildQuery({ limit: 25 })}`),
    apiFetch(`/api/expenses${buildQuery({ limit: 25 })}`),
  ]);

  state.skus = skus;
  state.skuRows = skuRows;

  populateSkuControls();
  renderSummary(summary);
  renderAlerts(alerts);
  renderBreakdowns(breakdown);
  renderSkuLeaderboard();
  renderRecentLedgers(txs, exps);
}

function setFeedback(elementId, message, isError = false) {
  const el = document.getElementById(elementId);
  el.textContent = message;
  el.className = `feedback ${isError ? "err" : "ok"}`;
}

function initEventHandlers() {
  const today = new Date().toISOString().slice(0, 10);
  document.getElementById("txDate").value = today;
  document.getElementById("expDate").value = today;

  document.getElementById("txType").addEventListener("change", syncTxUnitPriceDefault);
  document.getElementById("txSku").addEventListener("change", syncTxUnitPriceDefault);

  document.getElementById("applyFiltersBtn").addEventListener("click", () => {
    state.filters.start_date = document.getElementById("filterStart").value;
    state.filters.end_date = document.getElementById("filterEnd").value;
    state.filters.category = document.getElementById("filterCategory").value;
    refreshDashboard();
  });

  document.getElementById("resetFiltersBtn").addEventListener("click", () => {
    document.getElementById("filterStart").value = "";
    document.getElementById("filterEnd").value = "";
    document.getElementById("filterCategory").value = "";
    state.filters = { start_date: "", end_date: "", category: "" };
    refreshDashboard();
  });

  document.getElementById("skuSearchInput").addEventListener("input", renderSkuLeaderboard);
  document.getElementById("skuClassFilter").addEventListener("change", renderSkuLeaderboard);

  document.querySelectorAll("[data-breakdown-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document
        .querySelectorAll("[data-breakdown-tab]")
        .forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.dataset.breakdownTab;
      document.getElementById("categoryBreakdownView").classList.toggle("hidden", tab !== "category");
      document.getElementById("monthBreakdownView").classList.toggle("hidden", tab !== "month");
    });
  });

  document.querySelectorAll("[data-ledger-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document
        .querySelectorAll("[data-ledger-tab]")
        .forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.dataset.ledgerTab;
      document.getElementById("recentTransactionsView").classList.toggle("hidden", tab !== "transactions");
      document.getElementById("recentExpensesView").classList.toggle("hidden", tab !== "expenses");
    });
  });

  document.getElementById("txForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const txType = document.getElementById("txType").value;
    const payload = {
      tx_date: document.getElementById("txDate").value,
      tx_type: txType,
      sku_id: document.getElementById("txSku").value,
      quantity: Number(document.getElementById("txQty").value),
      unit_price:
        txType === "wastage"
          ? 0.0
          : Number(document.getElementById("txUnitPrice").value),
      discount_amount:
        txType === "sale"
          ? Number(document.getElementById("txDiscount").value || 0)
          : 0.0,
      restocked:
        txType === "return" ? document.getElementById("txRestocked").checked : false,
      reason: document.getElementById("txReason").value,
    };

    try {
      await apiFetch("/api/transactions", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setFeedback("txFeedback", "Transaction recorded and analytics refreshed.");
      document.getElementById("txReason").value = "";
      await refreshDashboard();
    } catch (err) {
      setFeedback("txFeedback", err.message, true);
    }
  });

  document.getElementById("expForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      expense_date: document.getElementById("expDate").value,
      category: document.getElementById("expCategory").value,
      amount: Number(document.getElementById("expAmount").value),
      description: document.getElementById("expDescription").value,
    };

    try {
      await apiFetch("/api/expenses", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setFeedback("expFeedback", "Expense recorded and net profit updated.");
      document.getElementById("expAmount").value = "";
      document.getElementById("expDescription").value = "";
      await refreshDashboard();
    } catch (err) {
      setFeedback("expFeedback", err.message, true);
    }
  });

  document.getElementById("skuForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      sku_id: document.getElementById("newSkuId").value,
      name: document.getElementById("newSkuName").value,
      category: document.getElementById("newSkuCategory").value,
      unit_cost: Number(document.getElementById("newSkuCost").value),
      unit_price: Number(document.getElementById("newSkuPrice").value),
      stock_on_hand: Number(document.getElementById("newSkuStock").value),
      reorder_point: Number(document.getElementById("newSkuReorder").value),
      supplier_name: document.getElementById("newSkuSupplier").value,
    };

    try {
      await apiFetch("/api/skus", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setFeedback("skuFeedback", `SKU ${payload.sku_id} added to catalog.`);
      document.getElementById("skuForm").reset();
      await refreshDashboard();
    } catch (err) {
      setFeedback("skuFeedback", err.message, true);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initEventHandlers();
  refreshDashboard().catch((err) => {
    console.error("Failed to initialize dashboard:", err);
  });
});
