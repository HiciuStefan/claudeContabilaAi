import csv
import json
from pathlib import Path

from contabila_ai.storage.store import LedgerStore
from contabila_ai.classification.engine import classify_transaction
from contabila_ai.review.service import derive_review_severity


# ------------------------------------------------------------------
# Bank statement parsers
# ------------------------------------------------------------------

def _parse_csv_statement(path: str) -> list[dict]:
    transactions = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            amount_raw = row.get("amount") or row.get("suma") or row.get("Amount") or "0"
            try:
                amount = float(str(amount_raw).replace(",", ".").replace(" ", ""))
            except ValueError:
                amount = 0.0
            transactions.append({
                "posted_at": row.get("date") or row.get("data") or row.get("Date"),
                "description": row.get("description") or row.get("detalii") or row.get("Description"),
                "merchant": row.get("merchant") or row.get("beneficiar"),
                "amount": amount,
                "currency": row.get("currency") or row.get("moneda") or "RON",
                "balance": _safe_float(row.get("balance") or row.get("sold")),
            })
    return transactions


def _parse_json_statement(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return data
    return data.get("transactions", data.get("items", []))


def _safe_float(val) -> float | None:
    if val is None:
        return None
    try:
        return float(str(val).replace(",", ".").replace(" ", ""))
    except (ValueError, TypeError):
        return None


def parse_bank_statement(path: str) -> list[dict]:
    p = Path(path)
    if p.suffix.lower() == ".json":
        return _parse_json_statement(path)
    return _parse_csv_statement(path)


# ------------------------------------------------------------------
# Invoice parsers
# ------------------------------------------------------------------

def parse_invoice_source(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return data
    return data.get("invoices", data.get("items", [data] if isinstance(data, dict) else []))


# ------------------------------------------------------------------
# Import entry points
# ------------------------------------------------------------------

def import_bank_statement(
    store: LedgerStore,
    workspace_id: int,
    source_path: str,
) -> dict:
    raw_transactions = parse_bank_statement(source_path)
    facts = store.list_business_facts(workspace_id)

    enriched = []
    for tx in raw_transactions:
        classification = classify_transaction(tx, facts)
        tx.update(classification)
        sev = derive_review_severity(
            abs(tx.get("amount") or 0),
            tx.get("analysis_category"),
            tx.get("confidence"),
        )
        tx["review_severity"] = sev
        enriched.append(tx)

    import_batch_id = store.create_import_batch(
        source_name=Path(source_path).name,
        workspace_id=workspace_id,
        source_type="bank_statement",
    )
    store.insert_transactions(import_batch_id, enriched)

    return {
        "import_batch_id": import_batch_id,
        "transaction_count": len(enriched),
        "workspace_id": workspace_id,
    }


def import_invoice_documents(
    store: LedgerStore,
    workspace_id: int,
    role: str,
    source_path: str,
) -> dict:
    invoices = parse_invoice_source(source_path)
    import_batch_id = store.create_import_batch(
        source_name=Path(source_path).name,
        workspace_id=workspace_id,
        source_type=f"{role}_invoice",
    )
    store.insert_invoices(workspace_id, import_batch_id, role, invoices)
    return {
        "invoice_count": len(invoices),
        "import_batch_id": import_batch_id,
        "workspace_id": workspace_id,
    }
