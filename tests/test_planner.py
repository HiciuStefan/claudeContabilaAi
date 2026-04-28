import pytest
from contabila_ai.planning.planner import build_query_plan, execute_plan
from contabila_ai.storage.store import LedgerStore


def test_build_query_plan_extracts_direction_payments():
    plan = build_query_plan("cat am platit in 2026")
    assert plan.direction == "payments"


def test_build_query_plan_extracts_direction_receipts():
    plan = build_query_plan("cat am incasat in 2026")
    assert plan.direction == "receipts"


def test_build_query_plan_extracts_entity_catre():
    plan = build_query_plan("cat am platit catre Ai Excellence")
    assert plan.entity_name == "Ai Excellence"
    assert plan.direction == "payments"


def test_build_query_plan_extracts_year():
    plan = build_query_plan("cat am cheltuit in 2025")
    assert plan.year == 2025


def test_build_query_plan_extracts_category():
    plan = build_query_plan("cat am cheltuit pe motorina")
    assert plan.category_name == "motorina"


def test_build_query_plan_extracts_project_name():
    plan = build_query_plan("cat am platit pe proiectul Casa Noua")
    assert plan.project_name == "Casa Noua"


def test_build_query_plan_clarifies_ambiguous_relationship():
    plan = build_query_plan("care e relatia cu Ai Excellence")
    assert plan.support_level == "clarify"


def test_execute_plan_returns_filtered_results(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [
        {"posted_at": "2026-01-10", "description": "Motorina Petrom", "amount": -200.0, "analysis_category": "motorina"},
        {"posted_at": "2026-01-11", "description": "Incasare client", "amount": 5000.0},
    ])

    plan = build_query_plan("cat am cheltuit pe motorina", workspace_id=ws)
    result = execute_plan(plan, store)

    assert result["support_level"] == "exact"
    assert result["count"] == 1
    assert result["total"] == pytest.approx(-200.0)


def test_execute_plan_returns_clarify_for_relationship(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")

    plan = build_query_plan("care e relatia cu Ai Excellence", workspace_id=ws)
    result = execute_plan(plan, store)

    assert result["support_level"] == "clarify"
    assert "Ai Excellence" in result["answer"]
