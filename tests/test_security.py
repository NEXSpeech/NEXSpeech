import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from nex import security
from nex.app import app


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(security, "TOKEN", None)
    return TestClient(app)


def test_foreign_host_forbidden(c):
    r = c.get("/api/status", headers={"host": "attacker.example:8000"})
    assert r.status_code == 403


def test_ipv6_host_rejected(c):
    assert c.get("/api/status", headers={"host": "[::1]:8000"}).status_code == 403


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", None])
def test_own_hosts_allowed(c, host):
    headers = {"host": host} if host else {}
    assert c.get("/api/status", headers=headers).status_code == 200


def test_foreign_origin_ws_closed(c):
    with pytest.raises(WebSocketDisconnect) as exc:
        with c.websocket_connect("/ws", headers={"origin": "http://attacker.example"}):
            pass
    assert exc.value.code == 1008


def test_origin_with_other_port_rejected(c):
    r = c.get("/api/status", headers={"host": "127.0.0.1:8000", "origin": "http://127.0.0.1:3000"})
    assert r.status_code == 403


def test_matching_origin_allowed(c):
    r = c.get("/api/status", headers={"host": "127.0.0.1:8000", "origin": "http://127.0.0.1:8000"})
    assert r.status_code == 200


def test_token_mode_without_cookie_forbidden(c, monkeypatch):
    monkeypatch.setattr(security, "TOKEN", "s3cret")
    assert c.get("/api/status").status_code == 403


def test_token_mode_cookie_allows_reload(c, monkeypatch):
    monkeypatch.setattr(security, "TOKEN", "s3cret")
    r = c.get("/?t=s3cret", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert "nex=s3cret" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert c.get("/").status_code == 200
    assert c.get("/api/status").status_code == 200
    with c.websocket_connect("/ws"):
        pass


def test_token_mode_ws_without_cookie_closed(c, monkeypatch):
    monkeypatch.setattr(security, "TOKEN", "s3cret")
    with pytest.raises(WebSocketDisconnect) as exc:
        with c.websocket_connect("/ws"):
            pass
    assert exc.value.code == 1008


def test_wrong_token_forbidden(c, monkeypatch):
    monkeypatch.setattr(security, "TOKEN", "s3cret")
    assert c.get("/?t=nope").status_code == 403


def test_production_default_hosts_exclude_testserver():
    import importlib.util

    spec = importlib.util.spec_from_file_location("_fresh_security", security.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert fresh.ALLOWED_HOSTS == {"127.0.0.1", "localhost"}


def test_empty_token_fails_closed(c, monkeypatch):
    monkeypatch.setattr(security, "TOKEN", "")
    assert c.get("/api/status").status_code == 403
    assert c.get("/?t=", follow_redirects=False).status_code == 403
    assert c.get("/api/status", headers={"cookie": "nex="}).status_code == 403
