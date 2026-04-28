import pytest
from contabila_ai.storage.store import LedgerStore
from contabila_ai.memory.service import MemoryService, parse_instruction_to_facts


def test_parse_entity_type_partener():
    facts = parse_instruction_to_facts("Ai Excellence e partener")
    assert len(facts) == 1
    assert facts[0]["fact_type"] == "entity_type"
    assert facts[0]["subject_name"] == "Ai Excellence"
    assert facts[0]["fact_value"] == "partner"


def test_parse_entity_type_colaborator():
    facts = parse_instruction_to_facts("Radu Ionescu este colaborator")
    assert facts[0]["fact_value"] == "collaborator"


def test_parse_project_assignment_single():
    facts = parse_instruction_to_facts("Andrei lucreaza pe proiectul Alpha")
    assert facts[0]["fact_type"] == "project_assignment"
    assert facts[0]["subject_name"] == "Andrei"
    assert facts[0]["fact_value"] == "Alpha"


def test_parse_project_assignment_multiple():
    facts = parse_instruction_to_facts("Andrei si Mihai lucreaza pe proiectul Beta")
    assert len(facts) == 2
    subjects = {f["subject_name"] for f in facts}
    assert subjects == {"Andrei", "Mihai"}
    assert all(f["fact_value"] == "Beta" for f in facts)


def test_parse_category_period():
    facts = parse_instruction_to_facts("am facut o casa intre 2020-2024, si am facturi pentru asta")
    assert facts[0]["fact_type"] == "category_period"
    assert facts[0]["subject_name"] == "casa"
    assert facts[0]["fact_value"] == "2020-2024"


def test_parse_unknown_stores_as_note():
    facts = parse_instruction_to_facts("ceva aleatoriu care nu se potriveste")
    assert facts[0]["fact_type"] == "note"


def test_add_business_instruction_creates_structured_fact(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")

    svc = MemoryService(store)
    result = svc.add_instruction(workspace_id, "Ai Excellence e partener")

    assert result["instruction_id"] > 0
    facts = store.list_business_facts(workspace_id)
    assert facts[0]["subject_name"] == "Ai Excellence"
    assert facts[0]["fact_type"] == "entity_type"
    assert facts[0]["fact_value"] == "partner"


def test_multiple_instructions_accumulate(tmp_path):
    store = LedgerStore(tmp_path / "ledger.db")
    workspace_id = store.create_workspace("MobExc")
    svc = MemoryService(store)

    svc.add_instruction(workspace_id, "Ai Excellence e partener")
    svc.add_instruction(workspace_id, "Radu este colaborator")

    facts = store.list_business_facts(workspace_id)
    assert len(facts) == 2
