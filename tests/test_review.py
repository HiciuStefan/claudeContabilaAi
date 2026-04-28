import pytest
from contabila_ai.storage.store import LedgerStore
from contabila_ai.review.service import ReviewService, derive_review_severity
from contabila_ai.classification.engine import classify_transaction


def test_severity_critical_for_large_uncategorized(tmp_path):
    assert derive_review_severity(15000, None, None) == "critical"


def test_severity_high_for_large_or_low_confidence(tmp_path):
    assert derive_review_severity(3000, "motorina", 0.9) == "high"
    assert derive_review_severity(100, None, 0.2) == "high"


def test_severity_medium_for_mid_range(tmp_path):
    assert derive_review_severity(600, "motorina", 0.8) == "medium"


def test_severity_low_for_small(tmp_path):
    assert derive_review_severity(20, "motorina", 0.9) == "low"


def test_review_service_groups_by_severity(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("Test")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [
        {"description": "Big unknown", "amount": -15000.0, "review_severity": "critical"},
        {"description": "Medium tx", "amount": -700.0, "review_severity": "medium"},
    ])

    svc = ReviewService(store)
    groups = svc.list_review_groups(ws)
    severities = {g["severity"] for g in groups}

    assert "critical" in severities
    assert "medium" in severities


def test_classify_transaction_uses_keywords():
    result = classify_transaction({"description": "Plata motorina Petrom", "amount": -200.0})
    assert result["analysis_category"] == "motorina"


def test_classify_transaction_uses_business_memory():
    facts = [{"fact_type": "entity_type", "subject_name": "Ai Excellence", "fact_value": "partner"}]
    result = classify_transaction(
        {"description": "Transfer AI EXCELLENCE SRL", "merchant": "AI EXCELLENCE SRL", "amount": -1200.0},
        business_facts=facts,
    )
    assert result["entity_type"] == "partner"
