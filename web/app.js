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
  if (tabName === "memory") loadMemoryFacts();
  if (tabName === "review") loadReview();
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
      <span class="badge badge-${ws.status}">${statusLabel(ws.status)}</span>
    </div>`
    )
    .join("");
  container.querySelectorAll(".workspace-item").forEach((el) => {
    el.addEventListener("click", () =>
      openWorkspace({ id: Number(el.dataset.id), status: el.dataset.status, name: el.querySelector(".ws-name").textContent })
    );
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
  } else {
    setView("onboarding");
    setWizardStep(1);
    loadWizardStep(1);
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
      <div class="fact-item">
        <span class="fact-type">${esc(f.fact_type)}</span>
        <strong>${esc(f.subject_name)}</strong> → ${esc(f.fact_value)}
      </div>`)
    .join("");
}

async function loadReview() {
  const data = await api(`/api/review?workspace_id=${currentWorkspaceId}`);
  const container = document.getElementById("review-list");
  const groups = data.groups || [];
  if (!groups.length) { container.innerHTML = "<p>Niciun item de revizuit.</p>"; return; }
  container.innerHTML = groups
    .map((g) => `
      <div class="review-group severity-${g.severity}">
        <div class="review-group-title">${g.severity} (${g.items.length})</div>
        ${g.items.map(reviewItemHtml).join("")}
      </div>`)
    .join("");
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
  area.textContent = data.answer || JSON.stringify(data);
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
// Boot
// ----------------------------------------------------------------
setView("home");
loadWorkspaces();
