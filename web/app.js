"use strict";

// ----------------------------------------------------------------
// State
// ----------------------------------------------------------------
let currentWorkspaceId = null;
let currentWizardStep = 1;

// ----------------------------------------------------------------
// View management
// ----------------------------------------------------------------
function setView(mode) {
  document.getElementById("workspace-home").hidden    = mode !== "home";
  document.getElementById("onboarding-wizard").hidden = mode !== "onboarding";
  document.getElementById("workspace-app").hidden     = mode !== "app";
}

function setWizardStep(step) {
  currentWizardStep = step;
  for (let i = 1; i <= 5; i++) {
    document.getElementById(`wizard-step-${i}`).hidden = i !== step;
  }
  document.querySelectorAll(".step").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.step) === step);
  });
}

function setActiveTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.hidden = panel.id !== `tab-${tabName}`;
  });
  if (tabName === "transactions") loadTransactions();
  if (tabName === "invoices") loadInvoices();
  if (tabName === "matches") loadMatches();
  if (tabName === "memory") loadMemoryFacts();
  if (tabName === "review") loadReview();
  if (tabName === "categories") loadCategories();
}

// ----------------------------------------------------------------
// API helpers
// ----------------------------------------------------------------
async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  return res.json();
}

function post(path, body) {
  return api(path, { method: "POST", body: JSON.stringify(body) });
}

// ----------------------------------------------------------------
// Workspace Home
// ----------------------------------------------------------------
async function loadWorkspaces() {
  const data = await api("/api/workspaces");
  renderWorkspaceList(data.items || []);
}

function renderWorkspaceList(workspaces) {
  const container = document.getElementById("workspace-list");
  if (!workspaces.length) {
    container.innerHTML = '<p style="color:var(--text-muted);font-size:13px">Nicio firma adaugata inca.</p>';
    return;
  }
  container.innerHTML = workspaces
    .map(
      (ws) => `
    <div class="workspace-item" data-id="${ws.id}" data-status="${ws.status}">
      <div>
        <div class="ws-name">${esc(ws.name)}</div>
        <div class="ws-meta">${ws.import_count} importuri · ${ws.transaction_count} tranzactii</div>
      </div>
      <div style="display:flex;align-items:center;gap:8px">
        <span class="badge badge-${ws.status}">${statusLabel(ws.status)}</span>
        <button class="btn-delete" data-ws-id="${ws.id}" title="Sterge firma">✕</button>
      </div>
    </div>`
    )
    .join("");
  container.querySelectorAll(".workspace-item").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.closest(".btn-delete")) return;
      openWorkspace({ id: Number(el.dataset.id), status: el.dataset.status, name: el.querySelector(".ws-name").textContent });
    });
  });
  container.querySelectorAll(".btn-delete[data-ws-id]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const wsId = Number(btn.dataset.wsId);
      const name = btn.closest(".workspace-item").querySelector(".ws-name").textContent;
      if (!confirm(`Stergi firma "${name}" si toate datele ei?`)) return;
      await fetch(`/api/workspaces/${wsId}`, { method: "DELETE" });
      await loadWorkspaces();
    });
  });
}

function statusLabel(s) {
  return { needs_import: "Import", needs_review: "Review", ready: "Gata" }[s] || s;
}

async function createWorkspace(name) {
  const res = await post("/api/workspaces", { name });
  if (res.error) { alert(res.error); return; }
  await loadWorkspaces();
}

function openWorkspace(ws) {
  currentWorkspaceId = ws.id;
  document.getElementById("header-workspace-name").textContent = ws.name || "";
  if (ws.status === "ready") {
    setView("app");
    setActiveTab("questions");
  } else if (ws.status === "needs_review") {
    setView("onboarding");
    setWizardStep(3);
    loadWizardStep(3);
  } else {
    setView("onboarding");
    setWizardStep(1);
    loadWizardStep(1);
  }
}

// ----------------------------------------------------------------
// Wizard — import helpers
// ----------------------------------------------------------------
async function importFile(inputId, sourceType) {
  const input = document.getElementById(inputId);
  const statusEl = document.getElementById("import-status");
  if (!input.files.length) {
    statusEl.textContent = "Selecteaza un fisier mai intai.";
    return;
  }
  const file = input.files[0];
  statusEl.textContent = `Se importa ${file.name}...`;
  const form = new FormData();
  form.append("workspace_id", String(currentWorkspaceId));
  form.append("source_type", sourceType);
  form.append("file", file);
  try {
    const res = await fetch("/api/import", { method: "POST", body: form });
    const data = await res.json();
    if (data.error) {
      statusEl.textContent = `Eroare: ${data.error}`;
    } else {
      const count = data.transaction_count ?? data.invoice_count ?? 0;
      statusEl.textContent = `Import reusit: ${count} inregistrari din ${file.name}.`;
      input.value = "";
    }
  } catch (e) {
    statusEl.textContent = `Eroare de retea: ${e.message}`;
  }
}

// ----------------------------------------------------------------
// Wizard
// ----------------------------------------------------------------
async function loadWizardStep(step) {
  if (step === 3) loadReviewGroups();
  if (step === 4) loadChangeReviewItems();
  if (step === 5) checkReadiness();
}

async function loadReviewGroups() {
  const data = await api(`/api/review?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("review-groups-list");
  const groups = data.groups || [];
  if (!groups.length) {
    container.innerHTML = '<p style="color:var(--text-muted)">Niciun item de revizuit.</p>';
    return;
  }
  container.innerHTML = groups
    .map((g) => `
      <div class="review-group severity-${g.severity}">
        <div class="review-group-title">${g.severity} (${g.items.length})</div>
        ${g.items.map(reviewItemHtml).join("")}
      </div>`)
    .join("");
  container.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await post("/api/review/decision", {
        transaction_id: Number(btn.dataset.txId),
        decision: btn.dataset.action,
      });
      btn.closest(".review-item").remove();
      if (!container.querySelector(".review-item")) {
        container.innerHTML = '<p style="color:var(--success)">Toate itemele au fost rezolvate.</p>';
      }
    });
  });
}

function reviewItemHtml(item) {
  const amt = item.amount != null ? fmtAmount(item.amount) : "";
  return `
    <div class="review-item">
      <div class="ri-desc">${esc(item.description || "—")}</div>
      <div class="ri-amount">${amt}</div>
      <div class="ri-actions">
        <button class="accept" data-action="accept" data-tx-id="${item.id}">Accept</button>
        <button class="reject" data-action="reject" data-tx-id="${item.id}">Respinge</button>
      </div>
    </div>`;
}

async function loadChangeReviewItems() {
  const data = await api(`/api/change-review?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("change-review-list");
  const items = data.items || [];
  if (!items.length) {
    container.innerHTML = '<p style="color:var(--text-muted)">Nicio modificare propusa.</p>';
    return;
  }
  container.innerHTML = items
    .map((it) => `
      <div class="review-item" id="cr-${it.id}">
        <div class="ri-desc">
          <strong>${esc(it.field_name)}</strong>:
          <span style="color:var(--danger)">${esc(it.old_value || "—")}</span>
          → <span style="color:var(--success)">${esc(it.new_value || "—")}</span>
          <span style="color:var(--text-muted);font-size:12px"> · ${esc(it.reason)}</span>
        </div>
        <div class="ri-actions">
          <button class="accept" data-action="accept" data-id="${it.id}">Accept</button>
          <button class="reject" data-action="reject" data-id="${it.id}">Respinge</button>
        </div>
      </div>`)
    .join("");
  container.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await post("/api/change-review/decision", { item_id: Number(btn.dataset.id), decision: btn.dataset.action });
      document.getElementById(`cr-${btn.dataset.id}`).remove();
    });
  });
}

async function checkReadiness() {
  const data = await api(`/api/workspaces/${currentWorkspaceId}`);
  const p = document.querySelector("#wizard-step-5 p");
  if (data.status === "ready") {
    p.textContent = "Toate itemele critice au fost rezolvate. Poti incepe sa pui intrebari.";
  } else {
    p.textContent = `Workspace-ul are inca iteme de revizuit (status: ${data.status}).`;
  }
}

// ----------------------------------------------------------------
// Workspace App tabs
// ----------------------------------------------------------------
async function loadTransactions() {
  const data = await api(`/api/transactions?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("transactions-list");
  const items = data.items || [];
  if (!items.length) { container.innerHTML = "<p>Nicio tranzactie.</p>"; return; }
  container.innerHTML = items
    .map((t) => `
      <div class="data-row">
        <div>
          <div>${esc(t.description || "—")}</div>
          <div class="meta">${esc(t.posted_at || "")} · ${esc(t.merchant || "")}</div>
        </div>
        <div class="${t.amount >= 0 ? "amount-positive" : "amount-negative"}">${fmtAmount(t.amount)}</div>
      </div>`)
    .join("");
}

async function loadInvoices() {
  const data = await api(`/api/invoices?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("invoices-list");
  const items = data.items || [];
  if (!items.length) { container.innerHTML = "<p>Nicio factura.</p>"; return; }
  container.innerHTML = items
    .map((inv) => `
      <div class="data-row">
        <div>
          <div>${esc(inv.invoice_number || "—")} · ${esc(inv.role)}</div>
          <div class="meta">${esc(inv.counterparty_name || "")} · ${esc(inv.issued_at || "")}</div>
        </div>
        <div>${fmtAmount(inv.total_amount)} ${esc(inv.currency || "")}</div>
      </div>`)
    .join("");
}

async function loadMemoryFacts() {
  const data = await api(`/api/business-memory?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("memory-facts-list");
  const facts = data.facts || [];
  if (!facts.length) { container.innerHTML = "<p>Niciun fapt salvat.</p>"; return; }
  container.innerHTML = facts
    .map((f) => `
      <div class="fact-item" style="display:flex;align-items:center;gap:8px">
        <div style="flex:1">
          <span class="fact-type">${esc(f.fact_type)}</span>
          <strong>${esc(f.subject_name)}</strong> → ${esc(f.fact_value)}
        </div>
        <button class="btn-delete" data-fact-id="${f.id}" title="Sterge">✕</button>
      </div>`)
    .join("");
  container.querySelectorAll(".btn-delete[data-fact-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch(`/api/business-memory/${btn.dataset.factId}`, { method: "DELETE" });
      await loadMemoryFacts();
    });
  });
}

async function loadReview() {
  const data = await api(`/api/review?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("review-list");
  const groups = data.groups || [];
  if (!groups.length) { container.innerHTML = '<p style="color:var(--success)">Niciun item de revizuit.</p>'; return; }
  container.innerHTML = groups
    .map((g) => `
      <div class="review-group severity-${g.severity}">
        <div class="review-group-title">${g.severity} (${g.items.length})</div>
        ${g.items.map(reviewItemHtml).join("")}
      </div>`)
    .join("");
  container.querySelectorAll("[data-action]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await post("/api/review/decision", {
        transaction_id: Number(btn.dataset.txId),
        decision: btn.dataset.action,
      });
      btn.closest(".review-item").remove();
      if (!container.querySelector(".review-item")) {
        container.innerHTML = '<p style="color:var(--success)">Toate itemele au fost rezolvate.</p>';
      }
    });
  });
}

async function loadMatches() {
  const data = await api(`/api/invoice-matches?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("matches-list");
  const items = data.items || [];
  if (!items.length) { container.innerHTML = "<p>Niciun match propus inca. Importa facturi si extrase bancare.</p>"; return; }
  container.innerHTML = items.map((m) => `
    <div class="review-item" id="match-${m.id}" data-status="${m.status}">
      <div class="ri-desc">
        <div><strong>${esc(m.tx_description || "—")}</strong> · ${fmtAmount(m.tx_amount)} · ${esc(m.tx_posted_at || "")}</div>
        <div class="meta">
          Factura: ${esc(m.inv_number || "—")} · ${esc(m.inv_counterparty || "")} · ${fmtAmount(m.inv_amount)}
          · <em>${esc(m.match_kind)}</em> · conf. ${Math.round((m.confidence || 0) * 100)}%
          ${m.status !== "proposed" ? `· <span style="font-weight:600">${esc(m.status)}</span>` : ""}
        </div>
      </div>
      ${m.status === "proposed" ? `
      <div class="ri-actions">
        <button class="accept" data-match-id="${m.id}" data-dec="accept">Accept</button>
        <button class="reject" data-match-id="${m.id}" data-dec="reject">Respinge</button>
      </div>` : ""}
    </div>`).join("");
  container.querySelectorAll("[data-dec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await post("/api/invoice-matches/decision", { match_id: Number(btn.dataset.matchId), decision: btn.dataset.dec });
      await loadMatches();
    });
  });
}

// ----------------------------------------------------------------
// Questions
// ----------------------------------------------------------------
async function askQuestion(question) {
  const area = document.getElementById("answer-area");
  area.textContent = "Se calculeaza...";
  const data = await post("/api/ask", { workspace_id: currentWorkspaceId, question });
  if (data.support_level === "blocked") {
    area.innerHTML = `<span class="answer-blocked">⚠ ${esc(data.answer)}</span>`;
    return;
  }
  let html = `<p style="margin-bottom:${data.transactions?.length ? "12px" : "0"}">${esc(data.answer || JSON.stringify(data))}</p>`;
  if (data.transactions?.length) {
    html += `<div class="data-list">` +
      data.transactions.map((t) => `
        <div class="data-row">
          <div>
            <div>${esc(t.description || "—")}</div>
            <div class="meta">${esc(t.posted_at || "")}${t.merchant ? " · " + esc(t.merchant) : ""}</div>
          </div>
          <div class="${t.amount >= 0 ? "amount-positive" : "amount-negative"}">${fmtAmount(t.amount)}</div>
        </div>`).join("") +
      `</div>`;
  }
  area.innerHTML = html;
}

// ----------------------------------------------------------------
// Utils
// ----------------------------------------------------------------
function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtAmount(v) {
  if (v == null) return "—";
  return new Intl.NumberFormat("ro-RO", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v);
}

// ----------------------------------------------------------------
// Event wiring
// ----------------------------------------------------------------
document.getElementById("workspace-create-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("workspace-name-input");
  const name = input.value.trim();
  if (!name) return;
  input.value = "";
  await createWorkspace(name);
});

document.getElementById("wizard-next-1").addEventListener("click", () => { setWizardStep(2); loadWizardStep(2); });
document.getElementById("wizard-next-2").addEventListener("click", () => { setWizardStep(3); loadWizardStep(3); });
document.getElementById("wizard-next-3").addEventListener("click", () => { setWizardStep(4); loadWizardStep(4); });
document.getElementById("wizard-next-4").addEventListener("click", () => { setWizardStep(5); loadWizardStep(5); });
document.getElementById("wizard-finish-btn").addEventListener("click", () => {
  setView("app");
  setActiveTab("questions");
});

document.getElementById("save-instructions-btn").addEventListener("click", async () => {
  const text = document.getElementById("business-instructions-input").value.trim();
  const status = document.getElementById("memory-status");
  if (!text) return;
  const res = await post("/api/business-memory", { workspace_id: currentWorkspaceId, text });
  status.textContent = res.error ? `Eroare: ${res.error}` : `Salvat ${res.facts_count ?? 0} fapte.`;
});

document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
});

document.getElementById("back-to-home-btn").addEventListener("click", () => {
  currentWorkspaceId = null;
  document.getElementById("header-workspace-name").textContent = "";
  setView("home");
  loadWorkspaces();
});

document.getElementById("ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("question-input");
  const q = input.value.trim();
  if (!q) return;
  await askQuestion(q);
});

document.getElementById("memory-add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("memory-add-input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  await post("/api/business-memory", { workspace_id: currentWorkspaceId, text });
  await loadMemoryFacts();
});

// ----------------------------------------------------------------
// Import buttons (wizard step 1)
// ----------------------------------------------------------------
document.getElementById("import-bank-btn").addEventListener("click", () => importFile("import-bank-file", "bank_statement"));
document.getElementById("import-issued-btn").addEventListener("click", () => importFile("import-issued-file", "issued_invoice"));
document.getElementById("import-received-btn").addEventListener("click", () => importFile("import-received-file", "received_invoice"));

// ----------------------------------------------------------------
// Categories
// ----------------------------------------------------------------
let currentCategoryId = null;

async function loadCategories() {
  const data = await api(`/api/categories?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("categories-list");
  const items = data.items || [];
  document.getElementById("category-detail").hidden = true;
  if (!items.length) {
    container.innerHTML = '<p style="color:var(--text-muted)">Nicio categorie. Adauga una mai sus.</p>';
    return;
  }
  container.innerHTML = items.map((cat) => `
    <div class="data-row category-row" data-id="${cat.id}" data-name="${esc(cat.name)}" style="cursor:pointer">
      <div>
        <div><strong>${esc(cat.name)}</strong> <span style="font-size:11px;color:var(--text-muted)">${esc(cat.operational_scope)}</span></div>
        <div class="meta">${cat.transaction_count || 0} tranzactii</div>
      </div>
      <div style="display:flex;align-items:center;gap:10px">
        <div class="${(cat.total_amount || 0) >= 0 ? "amount-positive" : "amount-negative"}">${fmtAmount(cat.total_amount)}</div>
        <button class="btn-delete" data-cat-id="${cat.id}" title="Sterge categorie">✕</button>
      </div>
    </div>`).join("");

  container.querySelectorAll(".category-row").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.closest(".btn-delete")) return;
      openCategoryDetail(Number(row.dataset.id), row.dataset.name);
    });
  });
  container.querySelectorAll(".btn-delete[data-cat-id]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm(`Stergi categoria "${btn.closest(".category-row").querySelector("strong").textContent}"?`)) return;
      await fetch(`/api/categories/${btn.dataset.catId}`, { method: "DELETE" });
      document.getElementById("category-detail").hidden = true;
      await loadCategories();
    });
  });
}

async function openCategoryDetail(categoryId, categoryName) {
  currentCategoryId = categoryId;
  document.getElementById("category-detail").hidden = false;
  document.getElementById("category-detail-name").textContent = categoryName;
  setCategoryDetailTab("assigned");
}

function setCategoryDetailTab(tab) {
  document.getElementById("cat-tab-assigned").hidden = tab !== "assigned";
  document.getElementById("cat-tab-suggestions").hidden = tab !== "suggestions";
  document.querySelectorAll(".cat-tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.catTab === tab);
  });
  if (tab === "assigned") loadCategoryTransactions();
  if (tab === "suggestions") loadCategorySuggestions();
}

async function loadCategoryTransactions() {
  const data = await api(`/api/categories/${currentCategoryId}/transactions?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("cat-tab-assigned");
  const items = data.items || [];
  if (!items.length) { container.innerHTML = "<p>Nicio tranzactie in aceasta categorie.</p>"; return; }
  container.innerHTML = items.map((t) => `
    <div class="data-row">
      <div>
        <div>${esc(t.description || "—")}</div>
        <div class="meta">${esc(t.posted_at || "")} · ${esc(t.merchant || "")}</div>
      </div>
      <div class="${t.amount >= 0 ? "amount-positive" : "amount-negative"}">${fmtAmount(t.amount)}</div>
    </div>`).join("");
}

async function loadCategorySuggestions() {
  const data = await api(`/api/categories/${currentCategoryId}/suggestions?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("cat-suggestions-list");
  const items = data.items || [];
  if (!items.length) { container.innerHTML = "<p>Nicio sugestie gasita.</p>"; return; }
  container.innerHTML = items.map((t) => `
    <div class="review-item" id="sug-${t.id}">
      <div class="ri-desc">
        <div>${esc(t.description || "—")}</div>
        <div class="meta">${esc(t.posted_at || "")} · ${fmtAmount(t.amount)}</div>
      </div>
      <div class="ri-actions">
        <button class="accept" data-tx="${t.id}" data-dec="accept">Accept</button>
        <button data-tx="${t.id}" data-dec="reject">Ignora</button>
        <button data-tx="${t.id}" data-dec="accept_all_similar" style="font-size:11px">Accept tot similare</button>
      </div>
    </div>`).join("");
  container.querySelectorAll("[data-dec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await post(`/api/categories/${currentCategoryId}/suggestions/decision`, {
        transaction_id: Number(btn.dataset.tx),
        decision: btn.dataset.dec,
      });
      if (btn.dataset.dec === "accept_all_similar") {
        await loadCategorySuggestions();
      } else {
        document.getElementById(`sug-${btn.dataset.tx}`)?.remove();
      }
    });
  });
}

document.getElementById("category-create-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = document.getElementById("category-name-input").value.trim();
  const scope = document.getElementById("category-scope-input").value;
  if (!name) return;
  const res = await post("/api/categories", { workspace_id: currentWorkspaceId, name, operational_scope: scope });
  if (!res.error) {
    document.getElementById("category-name-input").value = "";
    await loadCategories();
  }
});

document.getElementById("category-detail-close").addEventListener("click", () => {
  document.getElementById("category-detail").hidden = true;
  currentCategoryId = null;
});

document.querySelectorAll(".cat-tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => setCategoryDetailTab(btn.dataset.catTab));
});

// ----------------------------------------------------------------
// Boot
// ----------------------------------------------------------------
setView("home");
loadWorkspaces();
