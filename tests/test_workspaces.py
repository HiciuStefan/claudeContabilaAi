import pytest
from contabila_ai.storage.store import LedgerStore


SAMPLE_TRANSACTIONS = [
    {"posted_at": "2026-01-10", "description": "Transfer", "amount": -500.0, "currency": "RON"},
    {"posted_at": "2026-01-11", "description": "Incasare", "amount": 1200.0, "currency": "RON"},
]


def test_store_creates_and_lists_named_workspaces(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")

    workspaces = store.list_workspaces()

    assert len(workspaces) == 1
    assert workspaces[0]["id"] == workspace_id
    assert workspaces[0]["name"] == "MobExc"
    assert workspaces[0]["status"] == "needs_import"


def test_store_assigns_imports_to_workspace(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")

    import_id = store.create_import_batch(
        source_name="statement.pdf",
        workspace_id=workspace_id,
        source_type="bank_statement",
    )
    store.insert_transactions(import_id, SAMPLE_TRANSACTIONS)

    workspaces = store.list_workspaces()

    assert workspaces[0]["import_count"] == 1
    assert workspaces[0]["transaction_count"] == len(SAMPLE_TRANSACTIONS)


def test_multiple_workspaces_are_isolated(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    id_a = store.create_workspace("FirmaA")
    id_b = store.create_workspace("FirmaB")

    batch_a = store.create_import_batch("a.csv", id_a)
    store.insert_transactions(batch_a, SAMPLE_TRANSACTIONS)

    txs_a = store.list_workspace_transactions(id_a)
    txs_b = store.list_workspace_transactions(id_b)

    assert len(txs_a) == 2
    assert len(txs_b) == 0


def test_workspace_status_needs_import_when_empty(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")

    status = store.compute_workspace_status(workspace_id)

    assert status == "needs_import"


def test_workspace_status_ready_after_clean_import(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")
    batch_id = store.create_import_batch("stmt.csv", workspace_id)
    store.insert_transactions(batch_id, SAMPLE_TRANSACTIONS)

    status = store.compute_workspace_status(workspace_id)

    assert status == "ready"


def test_workspace_status_needs_review_when_critical_items(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")
    batch_id = store.create_import_batch("stmt.csv", workspace_id)
    store.insert_transactions(
        batch_id,
        [{"posted_at": "2026-01-10", "description": "Big transfer", "amount": -50000.0, "review_severity": "critical"}],
    )

    status = store.compute_workspace_status(workspace_id)

    assert status == "needs_review"
