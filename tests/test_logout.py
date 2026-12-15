import asyncio
from types import SimpleNamespace

from fastapi import Request

from oceens.core import auth
from oceens.core.database import create_db_and_tables

ADMIN = "admin@epf.fr"


def test_an_entra_session_ends_at_the_logout_too(monkeypatch):
    create_db_and_tables()
    token = {"access_token": "x"}
    msal_app = SimpleNamespace(acquire_token_by_authorization_code=lambda **_: token)
    graph = SimpleNamespace(json=lambda: {"mail": ADMIN, "displayName": "Admin"})
    monkeypatch.setattr(auth, "_build_msal_app", lambda: msal_app)
    monkeypatch.setattr(auth.requests, "get", lambda *_, **__: graph)
    session = {}
    request = Request({"type": "http", "headers": [], "query_string": b"code=x", "session": session})
    asyncio.run(auth.auth_callback(request))
    copy = dict(session)
    assert copy["user"] == {"name": "Admin", "email": ADMIN}
    assert not auth.is_ended(copy)

    asyncio.run(auth.logout(request))

    assert auth.is_ended(copy)


def test_an_ended_session_is_forgotten_once_its_cookie_has_expired(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth, "_ended_sessions", {})
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    auth.end_session({"id": "first"})
    now[0] += auth.SESSION_IDLE_SECONDS
    assert auth.is_ended({"id": "first"})

    now[0] += 1
    auth.end_session({"id": "second"})

    assert list(auth._ended_sessions) == ["second"]
