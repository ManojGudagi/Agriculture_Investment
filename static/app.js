const state = {
  data: null,
  cycleId: (() => {
    const raw = localStorage.getItem("farm_cycle_id");
    const parsed = raw ? Number(raw) : null;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  })(),
};

const $ = (id) => document.getElementById(id);

function formatINR(value) {
  const num = Number(value || 0);
  const sign = num < 0 ? "-" : "";
  return sign + "₹" + Math.abs(num).toLocaleString("en-IN", {
    minimumFractionDigits: num % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  });
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3000);
}

function applyLanguage(lang) {
  setSavedLang(lang);
  document.documentElement.lang = lang;
  if ($("lang-select")) $("lang-select").value = lang;
  if ($("auth-lang-select")) $("auth-lang-select").value = lang;

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = tr(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = tr(el.dataset.i18nPlaceholder);
  });

  if (state.data) {
    renderAll();
  }
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
  });
  if (res.status === 401) {
    showAuthScreen();
    throw new Error("Session locked");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || "Request failed");
  }
  return body;
}

function showAuthScreen() {
  $("auth-screen").classList.remove("hidden");
  $("app-shell").classList.add("hidden");
  $("pin-input").value = "";
  $("pin-input").focus();
}

function showAppShell() {
  $("auth-screen").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
}

function openModal(id) {
  $(id).classList.remove("hidden");
}

function closeModal(id) {
  $(id).classList.add("hidden");
}

async function init() {
  applyLanguage(getSavedLang());
  bindEvents();
  try {
    const auth = await fetch("/api/auth/status", { credentials: "same-origin" }).then((r) => r.json());
    if (auth.authenticated) {
      showAppShell();
      await loadDashboard();
    } else {
      showAuthScreen();
    }
  } catch {
    showAuthScreen();
  }
}

async function loadDashboard() {
  const qs = state.cycleId ? `?cycle_id=${encodeURIComponent(state.cycleId)}` : "";
  state.data = await api(`/api/dashboard${qs}`);
  if (state.data?.active_cycle?.id) {
    state.cycleId = Number(state.data.active_cycle.id);
    localStorage.setItem("farm_cycle_id", String(state.cycleId));
  }
  renderAll();
}

function renderAll() {
  const d = state.data;
  if (!d) return;

  const {
    settings,
    cycles,
    active_cycle,
    kpis,
    expense_breakdown,
    harvest_sales,
    harvest_expenses,
    meta,
  } = d;

  // Cycle Switcher & Export Link
  const cycleSel = $("cycle-select");
  cycleSel.innerHTML = (cycles || [])
    .map((c) => {
      const label = `${c.name} (${formatINR(c.net_profit)})`;
      return `<option value="${Number(c.id)}">${escapeHtml(label)}</option>`;
    })
    .join("");
  if (active_cycle?.id) {
    cycleSel.value = String(active_cycle.id);
  }
  if ($("btn-download-excel") && active_cycle?.id) {
    $("btn-download-excel").href = `/api/export-excel?cycle_id=${Number(active_cycle.id)}`;
  }

  // Header & Banner
  $("farm-title").textContent = settings.farm_name;
  $("plot-badge").textContent = settings.plot_size;
  $("admin-badge").classList.toggle("hidden", !settings.is_admin);
  $("default-pin-banner").classList.toggle("hidden", !settings.using_default_pin);

  populateSelect($("he-type"), meta.harvest_expense_types, trExpenseType);

  // Crop datalist suggestions
  const cropList = $("crop-suggestions");
  cropList.innerHTML = "";
  const seenCrops = new Set();
  harvest_sales.forEach((s) => {
    if (!seenCrops.has(s.crop_name)) {
      seenCrops.add(s.crop_name);
      const opt = document.createElement("option");
      opt.value = s.crop_name;
      cropList.appendChild(opt);
    }
  });

  // KPIs
  $("kpi-net-profit").textContent = formatINR(kpis.net_profit);
  $("kpi-net-profit-sub").textContent = tr("kpiNetProfitSub", { margin: kpis.profit_margin_pct });
  $("kpi-harvest-sales").textContent = formatINR(kpis.total_harvest_sales);
  $("kpi-harvest-sales-sub").textContent = tr("kpiHarvestSalesSub", {
    qty: kpis.total_bundles_sold.toLocaleString("en-IN"),
    count: kpis.sale_count,
  });
  $("kpi-harvest-cost").textContent = formatINR(kpis.total_harvest_cost);
  $("kpi-harvest-cost-sub").textContent = tr("kpiHarvestCostSub", {
    count: kpis.harvest_expense_count,
  });
  $("kpi-owner-profit").textContent = formatINR(kpis.profit_per_owner);
  $("kpi-owner-profit-sub").textContent = tr("kpiOwnerProfitSub", {
    p1: settings.owner1_name,
    p2: settings.owner2_name,
  });

  // 50/50 Split Banner
  $("split-headline").textContent = tr("splitHeadline", {
    p1: settings.owner1_name,
    p2: settings.owner2_name,
    amount: formatINR(kpis.profit_per_owner),
  });
  $("split-detail").textContent = tr("splitDetail", {
    sales: formatINR(kpis.total_harvest_sales),
    cost: formatINR(kpis.total_harvest_cost),
    net: formatINR(kpis.net_profit),
  });
  $("label-p1-share").textContent = tr("splitShareLabel", { name: settings.owner1_name });
  $("label-p2-share").textContent = tr("splitShareLabel", { name: settings.owner2_name });
  $("val-p1-share").textContent = formatINR(kpis.profit_per_owner);
  $("val-p2-share").textContent = formatINR(kpis.profit_per_owner);
  $("val-margin-pct").textContent = `${kpis.profit_margin_pct}%`;
  $("val-cost-split").textContent = `${formatINR(kpis.total_harvest_labor)} / ${formatINR(kpis.total_harvest_vehicle)}`;

  // Tab counts
  $("tab-sale-count").textContent = String(harvest_sales.length);
  $("tab-cost-count").textContent = String(harvest_expenses.length);

  renderOverview(kpis, expense_breakdown, harvest_sales);
  renderSalesTable(harvest_sales);
  renderHarvestExpensesTable(harvest_expenses);
}

function populateSelect(selectEl, items, labelFn = (x) => x) {
  const prev = selectEl.value;
  selectEl.innerHTML = items
    .map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(labelFn(item))}</option>`)
    .join("");
  if (prev && items.includes(prev)) selectEl.value = prev;
}

function renderOverview(kpis, expenseBreakdown, sales) {
  $("margin-pill").textContent = tr("marginPill", { margin: kpis.profit_margin_pct });

  // Render crisp SVG profit margin donut ring
  const pct = Math.max(0, Math.min(100, Number(kpis.profit_margin_pct || 0)));
  const r = 42;
  const circ = 2 * Math.PI * r;
  const dash = (pct / 100) * circ;
  $("margin-donut").innerHTML = `
    <svg width="112" height="112" viewBox="0 0 112 112">
      <circle cx="56" cy="56" r="${r}" fill="none" stroke="#fde68a" stroke-width="12" />
      <circle cx="56" cy="56" r="${r}" fill="none" stroke="#175c39" stroke-width="12"
        stroke-linecap="round" stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}"
        transform="rotate(-90 56 56)" />
      <text x="56" y="54" text-anchor="middle" font-size="18" font-weight="800" fill="#13251b">${pct.toFixed(1)}%</text>
      <text x="56" y="71" text-anchor="middle" font-size="10" font-weight="700" fill="#566b5f">${escapeHtml(tr("splitMarginLabel"))}</text>
    </svg>
  `;

  const maxVal = Math.max(
    kpis.total_harvest_sales,
    kpis.total_harvest_cost,
    Math.abs(kpis.net_profit),
    1
  );

  const waterfallRows = [
    { label: tr("wfGrossSales"), value: kpis.total_harvest_sales, cls: "teal" },
    { label: tr("wfHarvestCost"), value: kpis.total_harvest_cost, cls: "red" },
    { label: tr("wfNetProfit"), value: kpis.net_profit, cls: kpis.net_profit >= 0 ? "" : "red" },
  ];

  $("waterfall-chart").innerHTML = waterfallRows
    .map((r) => {
      const pct = Math.min(100, Math.max(0, (Math.abs(r.value) / maxVal) * 100));
      return `
        <div class="bar-row">
          <div class="bar-meta">
            <span>${escapeHtml(r.label)}</span>
            <strong>${formatINR(r.value)}</strong>
          </div>
          <div class="bar-track">
            <div class="bar-fill ${r.cls}" style="width:${pct.toFixed(1)}%"></div>
          </div>
        </div>
      `;
    })
    .join("");

  if (expenseBreakdown.length === 0) {
    $("expense-breakdown").innerHTML = `<div class="empty-state">${escapeHtml(tr("emptyCostsChart"))}</div>`;
  } else {
    $("expense-breakdown").innerHTML = expenseBreakdown
      .map((c) => `
        <div class="bar-row">
          <div class="bar-meta">
            <span>${escapeHtml(trExpenseType(c.expense_type))} <span class="muted tiny">(${c.count})</span></span>
            <strong>${formatINR(c.total)} <span class="muted tiny">(${c.share_pct}%)</span></strong>
          </div>
          <div class="bar-track">
            <div class="bar-fill amber" style="width:${Math.min(100, c.share_pct)}%"></div>
          </div>
        </div>
      `)
      .join("");
  }

  if (sales.length === 0) {
    $("crop-performance").innerHTML = `<div class="empty-state">${escapeHtml(tr("emptySales"))}</div>`;
    return;
  }

  const totalRev = sales.reduce((acc, s) => acc + Number(s.total_sales || 0), 0);
  $("crop-performance").innerHTML = sales
    .map((s) => {
      const sharePct = totalRev > 0 ? ((s.total_sales / totalRev) * 100).toFixed(1) : "0.0";
      return `
        <div class="crop-card">
          <div class="crop-card-top">
            <div>
              <div class="crop-name">${escapeHtml(s.crop_name)}</div>
              <div class="muted tiny">${s.quantity_sold.toLocaleString("en-IN")} ${escapeHtml(s.unit)} @ ${formatINR(s.price_per_unit)}</div>
            </div>
            <span class="pill pill-green">${escapeHtml(tr("pctOfSales", { pct: sharePct }))}</span>
          </div>
          <div class="crop-kv"><span>${escapeHtml(tr("totalSalesLabel"))}</span><strong>${formatINR(s.total_sales)}</strong></div>
          <div class="bar-track">
            <div class="bar-fill teal" style="width:${Math.min(100, Number(sharePct))}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderSalesTable(sales) {
  const q = $("sale-search").value.trim().toLowerCase();
  const filtered = sales.filter((s) => {
    if (!q) return true;
    return `${s.crop_name} ${s.notes} ${s.sale_date}`.toLowerCase().includes(q);
  });

  $("sales-empty").classList.toggle("hidden", filtered.length > 0);
  $("sales-tbody").innerHTML = filtered
    .map((s) => `
      <tr>
        <td>${escapeHtml(s.sale_date || "—")}</td>
        <td><strong>${escapeHtml(s.crop_name)}</strong></td>
        <td>${escapeHtml(s.unit)}</td>
        <td class="num">${s.quantity_sold.toLocaleString("en-IN")}</td>
        <td class="num">${formatINR(s.price_per_unit)}</td>
        <td class="num"><strong>${formatINR(s.total_sales)}</strong></td>
        <td class="muted tiny">${escapeHtml(s.notes)}</td>
        <td class="actions-col">
          <button class="btn btn-sm btn-outline" data-action="edit-sale" data-id="${Number(s.id)}">${escapeHtml(tr("btnEdit"))}</button>
          <button class="btn btn-danger-ghost" data-action="delete-sale" data-id="${Number(s.id)}">${escapeHtml(tr("btnDelete"))}</button>
        </td>
      </tr>
    `)
    .join("");

  if (filtered.length > 0) {
    const sumQty = filtered.reduce((a, s) => a + s.quantity_sold, 0);
    const sumSales = filtered.reduce((a, s) => a + s.total_sales, 0);
    $("sales-tfoot").innerHTML = `
      <tr>
        <td colspan="3">${escapeHtml(tr("totalCropsRow", { count: filtered.length }))}</td>
        <td class="num">${sumQty.toLocaleString("en-IN")}</td>
        <td class="num">—</td>
        <td class="num">${formatINR(sumSales)}</td>
        <td colspan="2"></td>
      </tr>
    `;
    $("sales-cards").innerHTML = `
      <div class="m-total-card">
        <span>${escapeHtml(tr("totalCropsRow", { count: filtered.length }))}</span>
        <span>${formatINR(sumSales)}</span>
      </div>
    ` + filtered.map((s) => `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <div class="m-card-title">${escapeHtml(s.crop_name)}</div>
            <div class="muted tiny">${escapeHtml(s.sale_date || "—")}</div>
          </div>
          <div class="m-card-amount">${formatINR(s.total_sales)}</div>
        </div>
        <div class="m-card-meta">
          <span>${s.quantity_sold.toLocaleString("en-IN")} ${escapeHtml(s.unit)}</span>
          <span>@ ${formatINR(s.price_per_unit)} / ${escapeHtml(s.unit)}</span>
        </div>
        ${s.notes ? `<div class="muted tiny">${escapeHtml(s.notes)}</div>` : ""}
        <div class="m-card-actions">
          <button class="btn btn-sm btn-outline" data-action="edit-sale" data-id="${Number(s.id)}">${escapeHtml(tr("btnEdit"))}</button>
          <button class="btn btn-danger-ghost" data-action="delete-sale" data-id="${Number(s.id)}">${escapeHtml(tr("btnDelete"))}</button>
        </div>
      </div>
    `).join("");
  } else {
    $("sales-tfoot").innerHTML = "";
    $("sales-cards").innerHTML = "";
  }
}

function renderHarvestExpensesTable(harvestExpenses) {
  $("harvest-exp-empty").classList.toggle("hidden", harvestExpenses.length > 0);
  $("harvest-exp-tbody").innerHTML = harvestExpenses
    .map((h) => `
      <tr>
        <td>${escapeHtml(h.expense_date || "—")}</td>
        <td><span class="pill pill-amber">${escapeHtml(trExpenseType(h.expense_type))}</span></td>
        <td><strong>${escapeHtml(h.description)}</strong></td>
        <td class="num"><strong>${formatINR(h.amount)}</strong></td>
        <td class="muted tiny">${escapeHtml(h.notes)}</td>
        <td class="actions-col">
          <button class="btn btn-sm btn-outline" data-action="edit-harvest-exp" data-id="${Number(h.id)}">${escapeHtml(tr("btnEdit"))}</button>
          <button class="btn btn-danger-ghost" data-action="delete-harvest-exp" data-id="${Number(h.id)}">${escapeHtml(tr("btnDelete"))}</button>
        </td>
      </tr>
    `)
    .join("");

  if (harvestExpenses.length > 0) {
    const sumAmt = harvestExpenses.reduce((a, h) => a + Number(h.amount || 0), 0);
    $("harvest-exp-tfoot").innerHTML = `
      <tr>
        <td colspan="3">${escapeHtml(tr("totalCostsRow"))}</td>
        <td class="num">${formatINR(sumAmt)}</td>
        <td colspan="2"></td>
      </tr>
    `;
    $("harvest-exp-cards").innerHTML = `
      <div class="m-total-card">
        <span>${escapeHtml(tr("totalCostsRow"))}</span>
        <span>${formatINR(sumAmt)}</span>
      </div>
    ` + harvestExpenses.map((h) => `
      <div class="m-card m-card-cost">
        <div class="m-card-head">
          <div>
            <span class="pill pill-amber">${escapeHtml(trExpenseType(h.expense_type))}</span>
            <div class="m-card-title" style="margin-top:6px;">${escapeHtml(h.description)}</div>
          </div>
          <div class="m-card-amount">${formatINR(h.amount)}</div>
        </div>
        <div class="m-card-meta">
          <span>${escapeHtml(h.expense_date || "—")}</span>
          ${h.notes ? `<span>${escapeHtml(h.notes)}</span>` : ""}
        </div>
        <div class="m-card-actions">
          <button class="btn btn-sm btn-outline" data-action="edit-harvest-exp" data-id="${Number(h.id)}">${escapeHtml(tr("btnEdit"))}</button>
          <button class="btn btn-danger-ghost" data-action="delete-harvest-exp" data-id="${Number(h.id)}">${escapeHtml(tr("btnDelete"))}</button>
        </div>
      </div>
    `).join("");
  } else {
    $("harvest-exp-tfoot").innerHTML = "";
    $("harvest-exp-cards").innerHTML = "";
  }
}

function openSaleModal(existing = null) {
  $("sale-modal-title").textContent = existing ? tr("modalSaleEdit") : tr("modalSaleAdd");
  $("sale-id").value = existing ? existing.id : "";
  $("sale-date").value = existing ? existing.sale_date : todayISO();
  $("sale-crop").value = existing ? existing.crop_name : "";
  $("sale-unit").value = existing ? existing.unit : "Bundle";
  $("sale-qty").value = existing ? existing.quantity_sold : "";
  $("sale-price").value = existing ? existing.price_per_unit : "";
  $("sale-notes").value = existing ? existing.notes : "";
  updateSalePreview();
  openModal("modal-sale");
}

function updateSalePreview() {
  const qty = parseFloat($("sale-qty").value) || 0;
  const price = parseFloat($("sale-price").value) || 0;
  $("sale-preview").textContent = tr("salePreview", { amount: formatINR(qty * price) });
}

function openHarvestExpenseModal(existing = null) {
  $("he-modal-title").textContent = existing ? tr("modalCostEdit") : tr("modalCostAdd");
  $("he-id").value = existing ? existing.id : "";
  $("he-date").value = existing ? existing.expense_date : todayISO();
  $("he-type").value = existing ? existing.expense_type : (state.data?.meta.harvest_expense_types[0] || "Labor Charge");
  $("he-desc").value = existing ? existing.description : "";
  $("he-amount").value = existing ? existing.amount : "";
  $("he-notes").value = existing ? existing.notes : "";
  openModal("modal-harvest-expense");
}

function openSettingsModal() {
  const s = state.data?.settings;
  if (!s) return;
  $("set-farm-name").value = s.farm_name;
  $("set-plot-size").value = s.plot_size;
  $("set-o1-name").value = s.owner1_name;
  $("set-o2-name").value = s.owner2_name;
  $("set-new-pin").value = "";
  $("admin-pin-section").classList.toggle("hidden", !s.is_admin);
  openModal("modal-settings");
}

function openCycleModal(existing = null) {
  const cycles = state.data?.cycles || [];
  $("cycle-modal-title").textContent = existing ? tr("modalCycleEdit") : tr("modalCycleAdd");
  $("cycle-id").value = existing ? existing.id : "";
  $("cycle-name").value = existing ? existing.name : tr("defaultNewCycleName", { num: cycles.length + 1 });
  $("cycle-start-date").value = existing ? (existing.start_date || todayISO()) : todayISO();
  $("cycle-notes").value = existing ? (existing.notes || "") : "";
  $("btn-delete-cycle").classList.toggle("hidden", !(existing && cycles.length > 1));
  openModal("modal-cycle");
}

function bindEvents() {
  $("lang-select").addEventListener("change", (ev) => applyLanguage(ev.target.value));
  $("auth-lang-select").addEventListener("change", (ev) => applyLanguage(ev.target.value));
  $("btn-toggle-pin").addEventListener("click", () => {
    const inp = $("pin-input");
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    $("btn-toggle-pin").textContent = show ? "🙈" : "👁️";
    inp.focus();
  });

  // Login
  $("login-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("auth-error").classList.add("hidden");
    try {
      await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: $("pin-input").value }),
      });
      showAppShell();
      await loadDashboard();
    } catch (err) {
      $("auth-error").textContent = tr("authInvalidPin");
      $("auth-error").classList.remove("hidden");
    }
  });

  $("btn-logout").addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    showAuthScreen();
  });

  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $("tab-" + btn.dataset.tab).classList.add("active");
    });
  });

  // Modal triggers
  $("btn-add-sale").addEventListener("click", () => openSaleModal());
  $("btn-add-sale-tab").addEventListener("click", () => openSaleModal());
  $("btn-mobile-add-sale").addEventListener("click", () => openSaleModal());
  $("btn-add-harvest-exp").addEventListener("click", () => openHarvestExpenseModal());
  $("btn-add-harvest-exp-tab").addEventListener("click", () => openHarvestExpenseModal());
  $("btn-mobile-add-cost").addEventListener("click", () => openHarvestExpenseModal());
  const openExcelModal = () => {
    $("imp-result").classList.add("hidden");
    openModal("modal-excel");
  };
  $("btn-excel").addEventListener("click", openExcelModal);
  $("btn-mobile-excel").addEventListener("click", openExcelModal);
  $("btn-settings").addEventListener("click", openSettingsModal);
  $("btn-open-settings-banner").addEventListener("click", openSettingsModal);
  $("cycle-select").addEventListener("change", async (ev) => {
    state.cycleId = Number(ev.target.value);
    localStorage.setItem("farm_cycle_id", String(state.cycleId));
    await loadDashboard();
  });
  $("btn-new-cycle").addEventListener("click", () => openCycleModal(null));
  $("btn-edit-cycle").addEventListener("click", () => {
    if (state.data?.active_cycle) openCycleModal(state.data.active_cycle);
  });

  $("cycle-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = $("cycle-id").value;
    const payload = {
      name: $("cycle-name").value,
      start_date: $("cycle-start-date").value,
      notes: $("cycle-notes").value,
    };
    try {
      const res = await api(id ? `/api/cycles/${id}` : "/api/cycles", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!id && res.id) {
        state.cycleId = Number(res.id);
        localStorage.setItem("farm_cycle_id", String(state.cycleId));
      }
      closeModal("modal-cycle");
      await loadDashboard();
      showToast(id ? tr("toastCycleUpdated") : tr("toastCycleCreated"));
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-delete-cycle").addEventListener("click", async () => {
    const id = $("cycle-id").value;
    if (!id || !confirm(tr("confirmDeleteCycle"))) return;
    try {
      await api(`/api/cycles/${id}`, { method: "DELETE" });
      state.cycleId = null;
      localStorage.removeItem("farm_cycle_id");
      closeModal("modal-cycle");
      await loadDashboard();
      showToast(tr("toastCycleDeleted"));
    } catch (err) {
      showToast(err.message);
    }
  });

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });
  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", (ev) => {
      if (ev.target === bd) bd.classList.add("hidden");
    });
  });

  // Live preview & filter
  ["sale-qty", "sale-price"].forEach((id) => {
    $(id).addEventListener("input", updateSalePreview);
  });
  $("sale-search").addEventListener("input", () => state.data && renderSalesTable(state.data.harvest_sales));

  // Save Harvest Sale
  $("sale-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = $("sale-id").value;
    const payload = {
      cycle_id: state.cycleId,
      sale_date: $("sale-date").value,
      crop_name: $("sale-crop").value,
      unit: $("sale-unit").value,
      quantity_sold: parseFloat($("sale-qty").value),
      price_per_unit: parseFloat($("sale-price").value),
      notes: $("sale-notes").value,
    };
    try {
      await api(id ? `/api/harvest-sales/${id}` : "/api/harvest-sales", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      closeModal("modal-sale");
      await loadDashboard();
      showToast(id ? tr("toastSaleUpdated") : tr("toastSaleAdded"));
    } catch (err) {
      showToast(err.message);
    }
  });

  // Save Overall Harvest Expense
  $("he-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const id = $("he-id").value;
    const payload = {
      cycle_id: state.cycleId,
      expense_date: $("he-date").value,
      expense_type: $("he-type").value,
      description: $("he-desc").value,
      amount: parseFloat($("he-amount").value),
      notes: $("he-notes").value,
    };
    try {
      await api(id ? `/api/harvest-expenses/${id}` : "/api/harvest-expenses", {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      closeModal("modal-harvest-expense");
      await loadDashboard();
      showToast(id ? tr("toastCostUpdated") : tr("toastCostAdded"));
    } catch (err) {
      showToast(err.message);
    }
  });

  // Save Settings
  $("settings-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const isAdmin = Boolean(state.data?.settings?.is_admin);
    const newPin = isAdmin ? $("set-new-pin").value.trim() : "";
    const payload = {
      farm_name: $("set-farm-name").value,
      plot_size: $("set-plot-size").value,
      owner1_name: $("set-o1-name").value,
      owner2_name: $("set-o2-name").value,
      new_pin: newPin || null,
    };
    try {
      await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      closeModal("modal-settings");
      await loadDashboard();
      showToast(tr("toastSettingsSaved"));
    } catch (err) {
      showToast(err.message);
    }
  });

  // Import Excel
  $("import-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const file = $("imp-file").files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("mode", $("imp-mode").value);
    if (state.cycleId) fd.append("cycle_id", String(state.cycleId));
    fd.append("file", file);
    const resultEl = $("imp-result");
    resultEl.className = "alert hidden";
    try {
      const res = await api("/api/import-excel", { method: "POST", body: fd });
      resultEl.className = "alert alert-success";
      resultEl.textContent = tr("importSuccess", {
        sales: res.sales_count,
        costs: res.harvest_expenses_count,
      });
      $("imp-file").value = "";
      await loadDashboard();
    } catch (err) {
      resultEl.className = "alert alert-error";
      resultEl.textContent = err.message;
    }
  });

  // Delegated table actions
  document.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-action]");
    if (!btn || !state.data) return;
    const action = btn.dataset.action;
    const id = Number(btn.dataset.id);

    try {
      if (action === "edit-sale") {
        const sale = state.data.harvest_sales.find((x) => x.id === id);
        if (sale) openSaleModal(sale);
      } else if (action === "delete-sale") {
        if (!confirm(tr("confirmDeleteSale"))) return;
        await api(`/api/harvest-sales/${id}`, { method: "DELETE" });
        await loadDashboard();
        showToast(tr("toastSaleDeleted"));
      } else if (action === "edit-harvest-exp") {
        const he = state.data.harvest_expenses.find((x) => x.id === id);
        if (he) openHarvestExpenseModal(he);
      } else if (action === "delete-harvest-exp") {
        if (!confirm(tr("confirmDeleteCost"))) return;
        await api(`/api/harvest-expenses/${id}`, { method: "DELETE" });
        await loadDashboard();
        showToast(tr("toastCostDeleted"));
      }
    } catch (err) {
      showToast(err.message);
    }
  });
}

document.addEventListener("DOMContentLoaded", init);
