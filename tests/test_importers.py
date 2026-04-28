import json
import csv
import pytest
from pathlib import Path
from contabila_ai.storage.store import LedgerStore
from contabila_ai.importing.importers import (
    import_bank_statement,
    import_invoice_documents,
    parse_bank_statement,
)


@pytest.fixture()
def csv_statement(tmp_path):
    p = tmp_path / "statement.csv"
    with open(p, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "description", "merchant", "amount", "currency"])
        writer.writeheader()
        writer.writerow({"date": "2026-01-10", "description": "Plata motorina", "merchant": "Petrom", "amount": "-200.00", "currency": "RON"})
        writer.writerow({"date": "2026-01-11", "description": "Incasare client", "merchant": "Ai Excellence SRL", "amount": "5000.00", "currency": "RON"})
    return str(p)


@pytest.fixture()
def json_statement(tmp_path):
    p = tmp_path / "statement.json"
    p.write_text(json.dumps([
        {"posted_at": "2026-01-10", "description": "Transfer", "amount": -15000.0, "currency": "RON"},
    ]), encoding="utf-8")
    return str(p)


@pytest.fixture()
def invoice_fixture(tmp_path):
    p = tmp_path / "invoices.json"
    p.write_text(json.dumps([{
        "invoice_number": "INV-001",
        "role": "issued",
        "issuer_name": "MobExc SRL",
        "counterparty_name": "Ai Excellence SRL",
        "issued_at": "2026-01-05",
        "currency": "RON",
        "total_amount": 5000.0,
    }]), encoding="utf-8")
    return str(p)


def test_parse_csv_statement(csv_statement):
    transactions = parse_bank_statement(csv_statement)
    assert len(transactions) == 2
    assert transactions[0]["amount"] == -200.0


def test_import_bank_statement_classifies_and_stores(tmp_path, csv_statement):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")

    result = import_bank_statement(store, ws, csv_statement)

    assert result["transaction_count"] == 2
    txs = store.list_workspace_transactions(ws)
    motorina = next(t for t in txs if "motorina" in (t["description"] or "").lower())
    assert motorina["analysis_category"] == "motorina"
    assert motorina["review_severity"] is not None


def test_import_assigns_critical_severity_for_large_uncategorized(tmp_path, json_statement):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")

    import_bank_statement(store, ws, json_statement)

    txs = store.list_workspace_transactions(ws)
    assert txs[0]["review_severity"] == "critical"


def test_import_invoice_records_workspace_and_role(tmp_path, invoice_fixture):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")

    result = import_invoice_documents(store, ws, "issued", invoice_fixture)

    assert result["invoice_count"] == 1
    invoices = store.list_workspace_invoices(ws)
    assert invoices[0]["role"] == "issued"
    assert invoices[0]["counterparty_name"] == "Ai Excellence SRL"
