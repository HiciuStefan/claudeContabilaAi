import pytest
from contabila_ai.storage.store import LedgerStore
from contabila_ai.matching.service import MatchingService


def _make_store_with_invoice_and_payment(tmp_path, tx_amount=-5000.0, inv_amount=5000.0):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [{
        "posted_at": "2026-01-15",
        "description": "Transfer Ai Excellence SRL",
        "merchant": "Ai Excellence SRL",
        "amount": tx_amount,
        "currency": "RON",
    }])
    store.insert_invoices(ws, batch, "issued", [{
        "invoice_number": "INV-001",
        "issuer_name": "MobExc SRL",
        "counterparty_name": "Ai Excellence SRL",
        "issued_at": "2026-01-05",
        "currency": "RON",
        "total_amount": inv_amount,
    }])
    return store, ws


def test_matching_service_matches_invoice_to_single_payment(tmp_path):
    store, ws = _make_store_with_invoice_and_payment(tmp_path)
    svc = MatchingService(store)

    matches = svc.match_workspace(workspace_id=ws)

    assert len(matches) == 1
    assert matches[0]["match_kind"] == "one_to_one"
    assert matches[0]["status"] == "proposed"
    assert matches[0]["residual_amount"] == 0.0


def test_matching_service_marks_clear_partial_payment(tmp_path):
    store, ws = _make_store_with_invoice_and_payment(tmp_path, tx_amount=-500.0, inv_amount=750.0)
    svc = MatchingService(store)

    matches = svc.match_workspace(workspace_id=ws)

    assert len(matches) == 1
    assert matches[0]["match_kind"] == "partial"
    assert matches[0]["matched_amount"] == 500.0
    assert matches[0]["residual_amount"] == pytest.approx(250.0)


def test_matching_stores_confidence_and_reasoning(tmp_path):
    store, ws = _make_store_with_invoice_and_payment(tmp_path)
    svc = MatchingService(store)

    matches = svc.match_workspace(workspace_id=ws)

    assert matches[0]["confidence"] > 0
    assert matches[0]["reasoning"]


def test_no_match_when_no_invoices(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [{"description": "Test", "amount": -100.0}])
    svc = MatchingService(store)

    matches = svc.match_workspace(workspace_id=ws)

    assert matches == []
