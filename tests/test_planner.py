from unittest.mock import MagicMock, patch

import pytest

from contabila_ai.planning.planner import build_query_plan, execute_plan
from contabila_ai.storage.store import LedgerStore


def _mock_client(intent: dict):
    client = MagicMock()
    client.extract_query_intent.return_value = intent
    return client


def _patch(intent: dict):
    return patch(
        "contabila_ai.planning.planner.get_llm_client",
        return_value=_mock_client(intent),
    )


# ------------------------------------------------------------------
# build_query_plan — intent mapping
# ------------------------------------------------------------------

def test_direction_payments():
    with _patch({"direction": "payments", "needs_clarification": False}):
        plan = build_query_plan("cat am platit in 2026")
    assert plan.direction == "payments"


def test_direction_receipts():
    with _patch({"direction": "receipts", "needs_clarification": False}):
        plan = build_query_plan("cat am incasat in 2026")
    assert plan.direction == "receipts"


def test_entity_name():
    with _patch({"entity_name": "Ai Excellence", "direction": "payments", "needs_clarification": False}):
        plan = build_query_plan("cat am platit catre Ai Excellence")
    assert plan.entity_name == "Ai Excellence"
    assert plan.direction == "payments"


def test_year():
    with _patch({"year": 2025, "needs_clarification": False}):
        plan = build_query_plan("cat am cheltuit in 2025")
    assert plan.year == 2025


def test_category_name():
    with _patch({"category_name": "motorina", "needs_clarification": False}):
        plan = build_query_plan("cat am cheltuit pe motorina")
    assert plan.category_name == "motorina"


def test_project_name():
    with _patch({"project_name": "Casa Noua", "needs_clarification": False}):
        plan = build_query_plan("cat am platit pe proiectul Casa Noua")
    assert plan.project_name == "Casa Noua"


def test_quarter_range():
    with _patch({"month": 7, "month_end": 9, "year": 2026, "needs_clarification": False}):
        plan = build_query_plan("cat am platit in trimestrul 3 2026")
    assert plan.month == 7
    assert plan.month_end == 9
    assert plan.year == 2026


def test_clarify_ambiguous():
    with _patch({"needs_clarification": True, "clarification_question": "Vrei plati sau incasari?"}):
        plan = build_query_plan("arata relatia cu Ai Excellence")
    assert plan.support_level == "clarify"
    assert plan.clarification_question == "Vrei plati sau incasari?"


def test_llm_error_falls_back_to_clarify():
    client = MagicMock()
    client.extract_query_intent.side_effect = RuntimeError("network error")
    with patch("contabila_ai.planning.planner.get_llm_client", return_value=client):
        plan = build_query_plan("cat am platit")
    assert plan.support_level == "clarify"


# ------------------------------------------------------------------
# execute_plan — SQL filtering
# ------------------------------------------------------------------

def test_execute_plan_filtered_by_category(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [
        {"posted_at": "2026-01-10", "description": "Motorina Petrom", "amount": -200.0, "analysis_category": "motorina"},
        {"posted_at": "2026-01-11", "description": "Incasare client", "amount": 5000.0},
    ])

    with _patch({"category_name": "motorina", "needs_clarification": False}):
        plan = build_query_plan("cat am cheltuit pe motorina", workspace_id=ws)
    result = execute_plan(plan, store)

    assert result["support_level"] == "exact"
    assert result["count"] == 1
    assert result["total"] == pytest.approx(-200.0)


def test_execute_plan_quarter_range(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")
    batch = store.create_import_batch("stmt.csv", ws)
    store.insert_transactions(batch, [
        {"posted_at": "2026-07-15", "description": "Cheltuiala iulie", "amount": -100.0},
        {"posted_at": "2026-09-20", "description": "Cheltuiala septembrie", "amount": -300.0},
        {"posted_at": "2026-10-01", "description": "Cheltuiala octombrie", "amount": -50.0},
    ])

    with _patch({"month": 7, "month_end": 9, "year": 2026, "needs_clarification": False}):
        plan = build_query_plan("cat am cheltuit in T3 2026", workspace_id=ws)
    result = execute_plan(plan, store)

    assert result["count"] == 2
    assert result["total"] == pytest.approx(-400.0)


def test_execute_plan_clarify_returns_question(tmp_path):
    store = LedgerStore(tmp_path / "db.db")
    ws = store.create_workspace("MobExc")

    with _patch({"needs_clarification": True, "clarification_question": "Vrei plati sau incasari?"}):
        plan = build_query_plan("arata relatia cu Ai Excellence", workspace_id=ws)
    result = execute_plan(plan, store)

    assert result["support_level"] == "clarify"
    assert "Vrei plati sau incasari?" in result["answer"]
