import pytest
from contabila_ai.storage.store import LedgerStore
from contabila_ai.change_review.service import ChangeReviewService
from contabila_ai.memory.service import MemoryService


def _seeded_store(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    # Transaction without category — will get one after memory is added
    store.insert_transactions(batch, [{
        "posted_at": "2026-01-10",
        "description": "Plata motorina Petrom",
        "merchant": "Petrom",
        "amount": -200.0,
        "analysis_category": None,
    }])
    return store, ws


def test_change_review_records_category_change_proposal(tmp_path):
    store, ws = _seeded_store(tmp_path)
    svc = ChangeReviewService(store)

    proposals = svc.refresh_for_workspace(workspace_id=ws)

    assert len(proposals) >= 1
    category_proposals = [p for p in proposals if p["field_name"] == "analysis_category"]
    assert category_proposals[0]["old_value"] == "fara categorie"
    assert category_proposals[0]["new_value"] == "motorina"
    assert category_proposals[0]["status"] == "pending"


def test_change_review_accept_updates_transaction(tmp_path):
    store, ws = _seeded_store(tmp_path)
    svc = ChangeReviewService(store)

    proposals = svc.refresh_for_workspace(workspace_id=ws)
    item_id = proposals[0]["id"]

    result = svc.apply_decision(item_id, "accept")

    assert result["ok"] is True
    txs = store.list_workspace_transactions(ws)
    assert txs[0]["analysis_category"] == "motorina"


def test_change_review_reject_does_not_update(tmp_path):
    store, ws = _seeded_store(tmp_path)
    svc = ChangeReviewService(store)

    proposals = svc.refresh_for_workspace(workspace_id=ws)
    item_id = proposals[0]["id"]

    svc.apply_decision(item_id, "reject")

    txs = store.list_workspace_transactions(ws)
    assert txs[0]["analysis_category"] is None


def test_change_review_entity_type_from_memory(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [{
        "description": "Transfer AI EXCELLENCE SRL",
        "merchant": "AI EXCELLENCE SRL",
        "amount": -1200.0,
        "entity_type": None,
    }])

    mem_svc = MemoryService(store)
    mem_svc.add_instruction(ws, "Ai Excellence e partener")

    svc = ChangeReviewService(store)
    proposals = svc.refresh_for_workspace(ws)

    entity_proposals = [p for p in proposals if p["field_name"] == "entity_type"]
    assert len(entity_proposals) >= 1
    assert entity_proposals[0]["new_value"] == "partner"
