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
def seeded_workspace(client):
    res = client.post("/api/workspaces", json={"name": "TestFirma"})
    return res.get_json()["workspace_id"]


def test_workspaces_endpoint_creates_and_lists_workspace(client):
    create_response = client.post("/api/workspaces", json={"name": "MobExc"})
    assert create_response.status_code == 200

    list_response = client.get("/api/workspaces")
    payload = list_response.get_json()

    assert payload["items"][0]["name"] == "MobExc"
    assert payload["items"][0]["status"] == "needs_import"


def test_create_workspace_requires_name(client):
    res = client.post("/api/workspaces", json={})
    assert res.status_code == 400


def test_get_workspace_returns_status(client, seeded_workspace):
    res = client.get(f"/api/workspaces/{seeded_workspace}")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "needs_import"


def test_index_contains_workspace_and_onboarding_sections(client):
    response = client.get("/")
    body = response.data.decode("utf-8")
    assert "workspace-home" in body
    assert "onboarding-wizard" in body
    assert "business-memory-panel" in body


def test_ask_route_blocks_when_workspace_has_critical_items(client, seeded_workspace):
    import contabila_ai.server.http as http_module
    store = http_module.store
    batch_id = store.create_import_batch("stmt.csv", seeded_workspace)
    store.insert_transactions(
        batch_id,
        [{"posted_at": "2026-01-10", "description": "Big", "amount": -50000.0, "review_severity": "critical"}],
    )

    response = client.post("/api/ask", json={"workspace_id": seeded_workspace, "question": "cat am cheltuit"})
    payload = response.get_json()
    assert payload["support_level"] == "blocked"
