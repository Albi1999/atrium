import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
from testkit.fakes import fake_embed

from atrium.api.app import create_app
from atrium.container import Container


def _sse_events(response) -> list[tuple[str, dict]]:
    events, name = [], None
    for line in response.iter_lines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            events.append((name, json.loads(line.split(":", 1)[1])))
    return events


def _wait_for(predicate, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"


def test_status_reports_disabled_workspace(client: TestClient) -> None:
    status = client.get("/api/status").json()
    assert status["workspace"] == {"mode": "disabled", "connected": False, "tools": 0}
    assert status["chat_model"]["provider"] == "gemini"


def test_google_sign_in_needs_workspace_enabled(client: TestClient) -> None:
    response = client.post("/api/workspace/connect")
    assert response.status_code == 409
    assert "WORKSPACE_MCP_MODE" in response.json()["detail"]


def test_google_sign_in_returns_the_authorization_url(workspace_settings, fake_models) -> None:
    env = {**workspace_settings.workspace_mcp_env, "FAKE_WORKSPACE_SIGNED_OUT": "1"}
    signed_out = workspace_settings.model_copy(update={"workspace_mcp_env": env})
    container = Container.build(signed_out, embed=fake_embed)
    with TestClient(create_app(signed_out, container)) as client:
        body = client.post("/api/workspace/connect").json()
    assert body["url"].startswith("https://accounts.google.com/")


def test_chat_streams_answer_and_persists_session(client: TestClient, fake_models) -> None:
    fake_models(lambda _: "Hi! I am Atrium.")
    with client.stream("POST", "/api/chat", json={"message": "Hello there"}) as response:
        events = _sse_events(response)

    kinds = [kind for kind, _ in events]
    assert kinds[0] == "session" and kinds[-1] == "done"
    assert "".join(data["text"] for kind, data in events if kind == "token") == "Hi! I am Atrium."

    session_id = events[0][1]["session_id"]
    [session] = client.get("/api/sessions").json()
    assert session == {**session, "id": session_id, "title": "Hello there"}

    history = client.get(f"/api/sessions/{session_id}").json()
    assert [m["role"] for m in history["messages"]] == ["user", "assistant"]

    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    assert client.get("/api/sessions").json() == []


def test_chat_reports_model_errors(client: TestClient, fake_models) -> None:
    def fail(_):
        raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")

    fake_models(fail)
    with client.stream("POST", "/api/chat", json={"message": "Hi"}) as response:
        events = _sse_events(response)
    [error] = [data for kind, data in events if kind == "error"]
    assert "rate limit" in error["message"]


def test_folder_lifecycle(client: TestClient, docs_folder: Path) -> None:
    folder = client.post("/api/folders", json={"path": str(docs_folder)}).json()
    ready = _wait_for(
        lambda: next((f for f in client.get("/api/folders").json() if f["status"] == "ready"), None)
    )
    assert ready["id"] == folder["id"] and ready["file_count"] == 2

    assert client.post("/api/folders", json={"path": "/does/not/exist"}).status_code == 400
    assert client.delete(f"/api/folders/{folder['id']}").status_code == 204
    assert client.get("/api/folders").json() == []


def test_manual_report_is_generated_and_exported(client: TestClient, fake_models) -> None:
    fake_models(lambda _: "# A calm Monday\n\n## Top priorities\n1. Review the ACME budget.")
    report_id = client.post("/api/reports").json()["id"]

    report = _wait_for(
        lambda: (r := client.get(f"/api/reports/{report_id}").json())["status"] != "running" and r
    )
    assert report["status"] == "ready", report.get("error")
    assert report["title"] == "A calm Monday"
    assert Path(report["export_path"]).read_text(encoding="utf-8").startswith("# A calm Monday")
    assert client.get("/api/reports").json()["reports"][0]["id"] == report_id


def test_built_frontend_is_served_with_spa_fallback(settings, fake_models, tmp_path) -> None:
    from testkit.fakes import fake_embed

    from atrium.api.app import create_app
    from atrium.container import Container

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>atrium</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("nope")
    settings = settings.model_copy(update={"static_dir": dist})

    with TestClient(create_app(settings, Container.build(settings, embed=fake_embed))) as client:
        assert client.get("/").text == "<html>atrium</html>"
        assert client.get("/chat/abc").text == "<html>atrium</html>"  # client-side route
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/favicon.svg").text == "<svg/>"
        assert client.get("/../secret.txt").text != "nope"
        assert client.get("/api/unknown").status_code == 404
        assert client.get("/api/health").json()["status"] == "ok"
