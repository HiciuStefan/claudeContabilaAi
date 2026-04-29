import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from contabila_ai.storage.store import LedgerStore

WEB_DIR = Path(__file__).parent.parent.parent.parent / "web"
DB_PATH = os.environ.get("CONTABILA_DB", "contabila.db")

app = Flask(__name__, static_folder=str(WEB_DIR))
store = LedgerStore(DB_PATH)


# ------------------------------------------------------------------
# Static UI
# ------------------------------------------------------------------

@app.get("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


# ------------------------------------------------------------------
# Workspaces
# ------------------------------------------------------------------

@app.get("/api/workspaces")
def list_workspaces():
    return jsonify({"items": store.list_workspaces()})


@app.post("/api/workspaces")
def create_workspace():
    payload = request.get_json(force=True) or {}
    name = str(payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Workspace name is required."}), 400
    try:
        workspace_id = store.create_workspace(name)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"workspace_id": workspace_id})


@app.get("/api/workspaces/<int:workspace_id>")
def get_workspace(workspace_id: int):
    ws = store.get_workspace(workspace_id)
    if not ws:
        return jsonify({"error": "Not found"}), 404
    status = store.compute_workspace_status(workspace_id)
    ws["status"] = status
    return jsonify(ws)


# ------------------------------------------------------------------
# Import
# ------------------------------------------------------------------

@app.post("/api/import")
def import_documents():
    from contabila_ai.importing.importers import import_bank_statement, import_invoice_documents
    from contabila_ai.matching.service import MatchingService
    from contabila_ai.change_review.service import ChangeReviewService

    # Support both multipart/form-data (browser upload) and JSON (tests/CLI)
    if request.files:
        workspace_id = int(request.form.get("workspace_id") or 0)
        source_type = str(request.form.get("source_type") or "bank_statement").strip()
        file = request.files.get("file")
        if not workspace_id or not file:
            return jsonify({"error": "workspace_id and file are required"}), 400
        suffix = Path(file.filename).suffix if file.filename else ".json"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        try:
            file.save(tmp.name)
            file_path = tmp.name
            result = _run_import(store, workspace_id, source_type, file_path)
        finally:
            tmp.close()
            os.unlink(tmp.name)
    else:
        payload = request.get_json(force=True) or {}
        workspace_id = int(payload.get("workspace_id") or 0)
        file_path = str(payload.get("file_path") or "").strip()
        source_type = str(payload.get("source_type") or "bank_statement").strip()
        if not workspace_id or not file_path:
            return jsonify({"error": "workspace_id and file_path are required"}), 400
        result = _run_import(store, workspace_id, source_type, file_path)

    if "error" in result:
        return jsonify(result), 400

    # Auto-trigger matching and change review after every import
    try:
        MatchingService(store).match_workspace(workspace_id)
        ChangeReviewService(store).refresh_for_workspace(workspace_id)
    except Exception:
        pass  # Non-fatal — import succeeded

    return jsonify(result)


def _run_import(store, workspace_id: int, source_type: str, file_path: str) -> dict:
    from contabila_ai.importing.importers import import_bank_statement, import_invoice_documents
    try:
        if source_type == "bank_statement":
            return import_bank_statement(store, workspace_id, file_path)
        elif source_type in ("issued_invoice", "received_invoice"):
            role = "issued" if source_type == "issued_invoice" else "received"
            return import_invoice_documents(store, workspace_id, role, file_path)
        else:
            return {"error": f"Unknown source_type: {source_type}"}
    except Exception as exc:
        return {"error": str(exc)}


# ------------------------------------------------------------------
# Transactions
# ------------------------------------------------------------------

@app.get("/api/transactions")
def list_transactions():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({"items": store.list_workspace_transactions(workspace_id)})


# ------------------------------------------------------------------
# Business memory
# ------------------------------------------------------------------

@app.post("/api/business-memory")
def add_business_memory():
    from contabila_ai.memory.service import MemoryService
    payload = request.get_json(force=True) or {}
    workspace_id = int(payload.get("workspace_id") or 0)
    raw_text = str(payload.get("text") or "").strip()
    if not workspace_id or not raw_text:
        return jsonify({"error": "workspace_id and text are required"}), 400
    svc = MemoryService(store)
    result = svc.add_instruction(workspace_id, raw_text)
    return jsonify(result)


@app.get("/api/business-memory")
def list_business_memory():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({
        "facts": store.list_business_facts(workspace_id),
        "instructions": store.list_business_instructions(workspace_id),
    })


# ------------------------------------------------------------------
# Invoices
# ------------------------------------------------------------------

@app.get("/api/invoices")
def list_invoices():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({"items": store.list_workspace_invoices(workspace_id)})


# ------------------------------------------------------------------
# Categories
# ------------------------------------------------------------------

@app.get("/api/categories")
def list_categories():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({"items": store.list_workspace_categories(workspace_id)})


@app.post("/api/categories")
def create_category():
    payload = request.get_json(force=True) or {}
    workspace_id = int(payload.get("workspace_id") or 0)
    name = str(payload.get("name") or "").strip()
    if not workspace_id or not name:
        return jsonify({"error": "workspace_id and name are required"}), 400
    try:
        category_id = store.create_category(
            workspace_id=workspace_id,
            name=name,
            description=str(payload.get("description") or ""),
            operational_scope=str(payload.get("operational_scope") or "unassigned"),
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"category_id": category_id})


@app.get("/api/categories/<int:category_id>/transactions")
def list_category_transactions(category_id: int):
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    cat = store.get_category(category_id)
    if not cat:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"items": store.list_transactions_for_category(workspace_id, cat["name"])})


@app.get("/api/categories/<int:category_id>/suggestions")
def category_suggestions(category_id: int):
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    cat = store.get_category(category_id)
    if not cat:
        return jsonify({"error": "Not found"}), 404
    candidates = store.list_candidate_transactions_for_category(workspace_id, cat["name"])
    return jsonify({"items": candidates})


@app.post("/api/categories/<int:category_id>/suggestions/decision")
def category_suggestion_decision(category_id: int):
    payload = request.get_json(force=True) or {}
    transaction_id = int(payload.get("transaction_id") or 0)
    decision = str(payload.get("decision") or "").strip()
    if not transaction_id or decision not in ("accept", "reject", "accept_all_similar"):
        return jsonify({"error": "transaction_id and decision required"}), 400
    cat = store.get_category(category_id)
    if not cat:
        return jsonify({"error": "Not found"}), 404

    if decision in ("accept", "accept_all_similar"):
        store.set_transaction_category(transaction_id, cat["name"])
        if decision == "accept_all_similar":
            candidates = store.list_candidate_transactions_for_category(
                cat["workspace_id"], cat["name"]
            )
            for tx in candidates:
                store.set_transaction_category(tx["id"], cat["name"])
    return jsonify({"ok": True, "decision": decision})


# ------------------------------------------------------------------
# Review
# ------------------------------------------------------------------

@app.get("/api/review")
def list_review():
    from contabila_ai.review.service import ReviewService
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    svc = ReviewService(store)
    return jsonify({"groups": svc.list_review_groups(workspace_id)})


@app.post("/api/review/decision")
def review_decision():
    payload = request.get_json(force=True) or {}
    transaction_id = int(payload.get("transaction_id") or 0)
    decision = str(payload.get("decision") or "").strip()
    if not transaction_id or decision not in ("accept", "reject", "skip"):
        return jsonify({"error": "transaction_id and decision (accept/reject/skip) required"}), 400
    with store._connect() as conn:
        conn.execute(
            "UPDATE transactions SET review_status = ? WHERE id = ?",
            (decision, transaction_id),
        )
    return jsonify({"ok": True})


# ------------------------------------------------------------------
# Change review
# ------------------------------------------------------------------

@app.get("/api/change-review")
def list_change_review():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({"items": store.list_change_review_items(workspace_id)})


@app.post("/api/change-review/decision")
def change_review_decision():
    from contabila_ai.change_review.service import ChangeReviewService
    payload = request.get_json(force=True) or {}
    item_id = int(payload.get("item_id") or 0)
    decision = str(payload.get("decision") or "").strip()
    if not item_id or decision not in ("accept", "reject", "skip"):
        return jsonify({"error": "item_id and decision required"}), 400
    svc = ChangeReviewService(store)
    return jsonify(svc.apply_decision(item_id, decision))


# ------------------------------------------------------------------
# Questions / planner
# ------------------------------------------------------------------

@app.post("/api/ask")
def ask():
    from contabila_ai.planning.planner import build_query_plan, execute_plan
    payload = request.get_json(force=True) or {}
    workspace_id = int(payload.get("workspace_id") or 0)
    question = str(payload.get("question") or "").strip()
    if not workspace_id or not question:
        return jsonify({"error": "workspace_id and question are required"}), 400

    if store.workspace_has_blocking_review_items(workspace_id):
        return jsonify({
            "answer": "Mai ai tranzactii critical sau high de revizuit inainte de intrebari serioase.",
            "support_level": "blocked",
            "transactions": [],
        })

    facts = store.list_business_facts(workspace_id)
    plan = build_query_plan(question, workspace_id=workspace_id, business_facts=facts)
    return jsonify(execute_plan(plan, store))


# ------------------------------------------------------------------
# Invoice matches
# ------------------------------------------------------------------

@app.get("/api/invoice-matches")
def list_invoice_matches():
    workspace_id = request.args.get("workspace_id", type=int)
    if not workspace_id:
        return jsonify({"error": "workspace_id is required"}), 400
    return jsonify({"items": store.list_invoice_matches_with_details(workspace_id)})


@app.post("/api/invoice-matches/decision")
def invoice_match_decision():
    payload = request.get_json(force=True) or {}
    match_id = int(payload.get("match_id") or 0)
    decision = str(payload.get("decision") or "").strip()
    if not match_id or decision not in ("accept", "reject"):
        return jsonify({"error": "match_id and decision (accept/reject) required"}), 400
    store.set_invoice_match_status(match_id, decision + "ed")
    return jsonify({"ok": True})


# ------------------------------------------------------------------
# Delete operations
# ------------------------------------------------------------------

@app.delete("/api/workspaces/<int:workspace_id>")
def delete_workspace(workspace_id: int):
    ws = store.get_workspace(workspace_id)
    if not ws:
        return jsonify({"error": "Not found"}), 404
    store.delete_workspace(workspace_id)
    return jsonify({"ok": True})


@app.delete("/api/categories/<int:category_id>")
def delete_category(category_id: int):
    cat = store.get_category(category_id)
    if not cat:
        return jsonify({"error": "Not found"}), 404
    store.delete_category(category_id)
    return jsonify({"ok": True})


@app.delete("/api/business-memory/<int:fact_id>")
def delete_business_fact(fact_id: int):
    store.delete_business_fact(fact_id)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
