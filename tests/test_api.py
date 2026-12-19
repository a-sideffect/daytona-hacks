"""API & CLI smoke tests using FastAPI TestClient (offline, zero credit spend)."""
import json

from fastapi.testclient import TestClient

from app.cli import main as cli_main
from app.main import app

client = TestClient(app)


def test_serve_index_html():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "NextStep Map" in resp.text
    assert "leaflet" in resp.text.lower()


def test_health_endpoint():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["opportunity_count"] >= 24
    assert "qwen" in data["sponsors"]
    assert "daytona" in data["sponsors"]
    assert "nosana" in data["sponsors"]
    assert "alook" in data["sponsors"]


def test_opportunities_filter_endpoint():
    resp = client.get("/api/opportunities?types=internship&paid=true&fields=Design")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 2
    assert all(m["paid"] is True for m in data["matches"])


def test_search_and_apply_endpoints():
    s = client.post(
        "/api/search",
        json={
            "query": "I'm a second-year student looking for a paid design internship near me",
            "demo_mode": True,
        },
    )
    assert s.status_code == 200
    payload = s.json()
    assert payload["total"] >= 2

    a = client.post(
        "/api/apply-draft",
        json={
            "opportunity_id": payload["matches"][0]["id"],
            "student_name": "Jordan",
            "student_profile": "Year 2 design student",
            "demo_mode": True,
        },
    )
    assert a.status_code == 200
    ad = a.json()
    assert ad["requires_human_approval"] is True
    assert ad["approved"] is False


def test_parse_interview_and_ics_endpoints():
    p = client.post(
        "/api/parse-interview",
        json={
            "text": "Interview with PixelKopi Studio for Product Design Intern on 2026-12-23 at 14:30 via Google Meet",
            "demo_mode": True,
        },
    )
    assert p.status_code == 200
    pd = p.json()
    assert "calendar.google.com" in pd["google_calendar_url"]

    ics_resp = client.post("/api/calendar.ics", json=pd["event"])
    assert ics_resp.status_code == 200
    assert "text/calendar" in ics_resp.headers["content-type"]
    assert "BEGIN:VCALENDAR" in ics_resp.text


def test_cli_search_outputs_valid_json(capsys):
    code = cli_main(
        [
            "search",
            "I'm a second-year student looking for a paid design internship near me",
            "--demo",
            "--json",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["total"] >= 2
    assert parsed["demo_mode_active"] is True


def test_sponsor_config_and_verify_endpoints(monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    monkeypatch.delenv("DAYTONA_API_KEY", raising=False)
    monkeypatch.delenv("NOSANA_API_KEY", raising=False)
    monkeypatch.delenv("NOSANA_MODEL", raising=False)

    cfg = client.post(
        "/api/sponsors/config",
        json={
            "qwen_api_key": "sk-test-key-9876",
            "persist_to_env": False,
        },
    )
    assert cfg.status_code == 200
    body = cfg.json()
    assert body["any_live"] is True
    assert body["sponsors"]["qwen"]["masked_key"] == "****9876"
    assert "sk-test-key-9876" not in cfg.text

    # Reset env and verify missing/unreachable statuses without burning credits
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    vr = client.post("/api/sponsors/verify", json={"alook_url": "http://127.0.0.1:1"})
    assert vr.status_code == 200
    vd = vr.json()
    assert vd["total"] == 4
    assert {item["sponsor"] for item in vd["results"]} == {"qwen", "daytona", "nosana", "alook"}


def test_cli_verify_outputs_valid_json(capsys, monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    code = cli_main(["verify", "--alook-url", "http://127.0.0.1:1", "--json"])
    assert code == 0
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["total"] == 4

