"""End-to-end smoke test: workspace creation → import → memory → ask."""
import json
import pytest
from contabila_ai.storage.store import LedgerStore
from contabila_ai.server.http import app as flask_app


@pytest.fixture()
def client(tmp_path):
    import contabila_ai.server.http as http_module
    http_module.store = LedgerStore(tmp_path / "test.db")
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


@pytest.fixture()
def sample_statement(tmp_path):
    p = tmp_path / "stmt.json"
    p.write_text(json.dumps([
        {"posted_at": "2026-01-10", "description": "Motorina Petrom", "merchant": "Petrom", "amount": -200.0, "currency": "RON"},
        {"posted_at": "2026-01-11", "description": "Incasare Ai Excellence SRL", "merchant": "Ai Excellence SRL", "amount": 5000.0, "currency": "RON"},
        {"posted_at": "2026-01-12", "description": "Transfer necunoscut mare", "amount": -20000.0, "currency": "RON"},
    ]), encoding="utf-8")
    return str(p)


def test_workspace_can_progress_from_import_to_ready(client, sample_statement):
    # Create workspace
    create_res = client.post("/api/workspaces", json={"name": "MobExc"})
    assert create_res.status_code == 200
    workspace_id = create_res.get_json()["workspace_id"]

    # Import bank statement
    import_res = client.post("/api/import", json={
        "workspace_id": workspace_id,
        "file_path": sample_statement,
        "source_type": "bank_statement",
    })
    assert import_res.status_code == 200
    assert import_res.get_json()["transaction_count"] == 3

    # Add business memory
    mem_res = client.post("/api/business-memory", json={
        "workspace_id": workspace_id,
        "text": "Ai Excellence e partener",
    })
    assert mem_res.status_code == 200
    assert mem_res.get_json()["facts_count"] >= 1

    # Workspace has critical item → blocked
    ask_res = client.post("/api/ask", json={
        "workspace_id": workspace_id,
        "question": "cat am cheltuit",
    })
    assert ask_res.get_json()["support_level"] == "blocked"

    # Workspace status should be needs_review
    status_res = client.get(f"/api/workspaces/{workspace_id}")
    assert status_res.get_json()["status"] in ("needs_review", "ready")


def test_workspace_ready_after_clean_import(client, tmp_path):
    p = tmp_path / "clean.json"
    p.write_text(json.dumps([
        {"posted_at": "2026-01-10", "description": "Motorina Petrom", "merchant": "Petrom", "amount": -200.0, "currency": "RON"},
    ]), encoding="utf-8")

    create_res = client.post("/api/workspaces", json={"name": "CleanFirma"})
    workspace_id = create_res.get_json()["workspace_id"]

    client.post("/api/import", json={
        "workspace_id": workspace_id,
        "file_path": str(p),
        "source_type": "bank_statement",
    })

    ask_res = client.post("/api/ask", json={
        "workspace_id": workspace_id,
        "question": "cat am cheltuit pe motorina",
    })
    data = ask_res.get_json()
    assert data["support_level"] == "exact"
    assert data["count"] == 1


def test_business_memory_then_change_review(client, tmp_path):
    from contabila_ai.change_review.service import ChangeReviewService
    import contabila_ai.server.http as http_module

    p = tmp_path / "stmt2.json"
    p.write_text(json.dumps([
        {"posted_at": "2026-01-10", "description": "Transfer AI EXCELLENCE SRL",
         "merchant": "AI EXCELLENCE SRL", "amount": -1200.0, "entity_type": None},
    ]), encoding="utf-8")

    create_res = client.post("/api/workspaces", json={"name": "MemFirma"})
    workspace_id = create_res.get_json()["workspace_id"]
    client.post("/api/import", json={"workspace_id": workspace_id, "file_path": str(p), "source_type": "bank_statement"})
    client.post("/api/business-memory", json={"workspace_id": workspace_id, "text": "Ai Excellence e partener"})

    store = http_module.store
    svc = ChangeReviewService(store)
    proposals = svc.refresh_for_workspace(workspace_id)

    entity_proposals = [p for p in proposals if p["field_name"] == "entity_type"]
    assert len(entity_proposals) >= 1
    assert entity_proposals[0]["new_value"] == "partner"
