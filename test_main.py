"""
Unit tests for all API endpoints.
Run with:  ./venv/bin/pytest test_main.py -v
"""
import pytest
from fastapi.testclient import TestClient

import main
from main import app, db, fake_users, pwd_context

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_token(username: str = "alice", password: str = "secret") -> str:
    """Obtain a JWT for the given user."""
    resp = client.post(
        "/auth/token",
        data={"username": username, "password": password},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def reset_db():
    """Reset the in-memory db and id counter before every test."""
    db.clear()
    main._next_id = 1
    yield
    db.clear()
    main._next_id = 1


# ===========================================================================
# Health check
# ===========================================================================
class TestRoot:
    def test_root_returns_200(self):
        resp = client.get("/")
        assert resp.status_code == 200
        assert resp.json() == {"message": "Task Manager API is running"}


# ===========================================================================
# Authentication  —  POST /auth/token
# ===========================================================================
class TestAuth:
    def test_login_valid_credentials_returns_token(self):
        resp = client.post("/auth/token", data={"username": "alice", "password": "secret"})
        assert resp.status_code == 200
        body = resp.json()
        assert "access_token" in body
        assert body["token_type"] == "bearer"

    def test_login_wrong_password_returns_401(self):
        resp = client.post("/auth/token", data={"username": "alice", "password": "wrong"})
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Incorrect username or password"

    def test_login_unknown_user_returns_401(self):
        resp = client.post("/auth/token", data={"username": "nobody", "password": "secret"})
        assert resp.status_code == 401

    def test_token_is_valid_jwt(self):
        from jose import jwt as jose_jwt
        token = get_token()
        payload = jose_jwt.decode(token, main.SECRET_KEY, algorithms=[main.ALGORITHM])
        assert payload["sub"] == "alice"

    def test_bob_can_login_with_his_password(self):
        resp = client.post("/auth/token", data={"username": "bob", "password": "password123"})
        assert resp.status_code == 200


# ===========================================================================
# Create task  —  POST /tasks
# ===========================================================================
class TestCreateTask:
    def test_create_task_without_token_returns_401(self):
        resp = client.post("/tasks", json={"title": "No auth"})
        assert resp.status_code == 401

    def test_create_task_with_invalid_token_returns_401(self):
        resp = client.post(
            "/tasks",
            json={"title": "Bad token"},
            headers={"Authorization": "Bearer this.is.invalid"},
        )
        assert resp.status_code == 401

    def test_create_task_returns_201_with_correct_fields(self):
        token = get_token()
        resp = client.post(
            "/tasks",
            json={"title": "Buy milk", "description": "2 litres"},
            headers=auth_headers(token),
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["id"] == 1
        assert body["title"] == "Buy milk"
        assert body["description"] == "2 litres"
        assert body["completed"] is False

    def test_create_task_default_completed_is_false(self):
        token = get_token()
        resp = client.post("/tasks", json={"title": "No flag"}, headers=auth_headers(token))
        assert resp.json()["completed"] is False

    def test_create_task_can_set_completed_true(self):
        token = get_token()
        resp = client.post(
            "/tasks",
            json={"title": "Done", "completed": True},
            headers=auth_headers(token),
        )
        assert resp.json()["completed"] is True

    def test_create_task_ids_auto_increment(self):
        token = get_token()
        headers = auth_headers(token)
        id1 = client.post("/tasks", json={"title": "First"}, headers=headers).json()["id"]
        id2 = client.post("/tasks", json={"title": "Second"}, headers=headers).json()["id"]
        assert id2 == id1 + 1

    def test_create_task_missing_title_returns_422(self):
        token = get_token()
        resp = client.post("/tasks", json={"description": "No title"}, headers=auth_headers(token))
        assert resp.status_code == 422


# ===========================================================================
# List tasks  —  GET /tasks
# ===========================================================================
class TestListTasks:
    def test_list_tasks_empty_returns_empty_list(self):
        resp = client.get("/tasks")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_tasks_returns_all_created_tasks(self):
        token = get_token()
        headers = auth_headers(token)
        client.post("/tasks", json={"title": "First"}, headers=headers)
        client.post("/tasks", json={"title": "Second"}, headers=headers)
        resp = client.get("/tasks")
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    def test_list_tasks_no_auth_required(self):
        resp = client.get("/tasks")
        assert resp.status_code == 200


# ===========================================================================
# Get single task  —  GET /tasks/{task_id}
# ===========================================================================
class TestGetTask:
    def test_get_existing_task_returns_200(self):
        token = get_token()
        client.post("/tasks", json={"title": "Find me"}, headers=auth_headers(token))
        resp = client.get("/tasks/1")
        assert resp.status_code == 200
        assert resp.json()["title"] == "Find me"

    def test_get_nonexistent_task_returns_404(self):
        resp = client.get("/tasks/999")
        assert resp.status_code == 404
        assert "999" in resp.json()["detail"]

    def test_get_task_no_auth_required(self):
        token = get_token()
        client.post("/tasks", json={"title": "Public"}, headers=auth_headers(token))
        resp = client.get("/tasks/1")
        assert resp.status_code == 200


# ===========================================================================
# Update task  —  PUT /tasks/{task_id}
# ===========================================================================
class TestUpdateTask:
    def test_update_title(self):
        token = get_token()
        client.post("/tasks", json={"title": "Old title"}, headers=auth_headers(token))
        resp = client.put("/tasks/1", json={"title": "New title"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "New title"

    def test_update_completed_flag(self):
        token = get_token()
        client.post("/tasks", json={"title": "Incomplete"}, headers=auth_headers(token))
        resp = client.put("/tasks/1", json={"completed": True})
        assert resp.json()["completed"] is True

    def test_update_only_supplied_fields_change(self):
        token = get_token()
        client.post(
            "/tasks",
            json={"title": "Original", "description": "Keep me"},
            headers=auth_headers(token),
        )
        resp = client.put("/tasks/1", json={"completed": True})
        body = resp.json()
        assert body["title"] == "Original"       # unchanged
        assert body["description"] == "Keep me"  # unchanged
        assert body["completed"] is True         # changed

    def test_update_nonexistent_task_returns_404(self):
        resp = client.put("/tasks/999", json={"title": "Ghost"})
        assert resp.status_code == 404

    def test_update_with_empty_body_returns_200_unchanged(self):
        token = get_token()
        client.post("/tasks", json={"title": "Stable"}, headers=auth_headers(token))
        resp = client.put("/tasks/1", json={})
        assert resp.status_code == 200
        assert resp.json()["title"] == "Stable"


# ===========================================================================
# Delete task  —  DELETE /tasks/{task_id}
# ===========================================================================
class TestDeleteTask:
    def test_delete_existing_task_returns_204(self):
        token = get_token()
        client.post("/tasks", json={"title": "Temp"}, headers=auth_headers(token))
        resp = client.delete("/tasks/1")
        assert resp.status_code == 204

    def test_deleted_task_no_longer_exists(self):
        token = get_token()
        client.post("/tasks", json={"title": "Gone"}, headers=auth_headers(token))
        client.delete("/tasks/1")
        resp = client.get("/tasks/1")
        assert resp.status_code == 404

    def test_delete_nonexistent_task_returns_404(self):
        resp = client.delete("/tasks/999")
        assert resp.status_code == 404

    def test_delete_removes_only_target_task(self):
        token = get_token()
        headers = auth_headers(token)
        client.post("/tasks", json={"title": "Keep"}, headers=headers)
        client.post("/tasks", json={"title": "Delete me"}, headers=headers)
        client.delete("/tasks/2")
        tasks = client.get("/tasks").json()
        assert len(tasks) == 1
        assert tasks[0]["title"] == "Keep"


# ===========================================================================
# WebSocket  —  ws://localhost/ws/tasks
# ===========================================================================
class TestWebSocket:
    def test_websocket_accepts_connection(self):
        with client.websocket_connect("/ws/tasks") as ws:
            pass  # no exception means the connection was accepted

    def test_websocket_echo(self):
        with client.websocket_connect("/ws/tasks") as ws:
            ws.send_text("ping")
            msg = ws.receive_text()
            assert msg == '{"echo":"ping"}'

    def test_websocket_receives_broadcast_on_task_create(self):
        token = get_token()
        with client.websocket_connect("/ws/tasks") as ws:
            client.post(
                "/tasks",
                json={"title": "Broadcast me"},
                headers=auth_headers(token),
            )
            msg = ws.receive_text()
            import json
            data = json.loads(msg)
            assert data["event"] == "task_created"
            assert data["title"] == "Broadcast me"
            assert data["by"] == "alice"
