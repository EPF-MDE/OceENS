import asyncio
from types import SimpleNamespace

import pytest
from fastapi import Request

from oceens import llm_catalog
from oceens.core import auth
from oceens.main import create_app
from tests.seeded_app import ADMIN, Client, seeded_database, sign_in
from tests.sign_in_configurations import ENTRA


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


@pytest.fixture
def entra_app():
    return create_app(auth.read_sign_in_settings({**ENTRA, "ALLOWED_DOMAINS": "epf.fr"}))


def with_cookie(value):
    client = Client()
    client.cookies.set("session", value)
    return client


def is_signed_in(client):
    return client.get("/").status_code == 307


def test_the_entra_logout_only_touches_the_session_cookie(entra_app):
    session = {"user": {"email": "lea@epf.fr"}}
    request = Request({"type": "http", "headers": [(b"cookie", b"session_token=x")], "session": session, "app": entra_app})

    answer = asyncio.run(auth.logout(request))

    assert session == {}
    assert "/test-tenant/oauth2/v2.0/logout?" in answer.headers["location"]
    assert "set-cookie" not in answer.headers


def test_a_copy_of_the_cookie_is_worth_nothing_after_the_logout():
    client, elsewhere = sign_in(ADMIN), sign_in(ADMIN)
    copy = client.cookies["session"]
    assert is_signed_in(with_cookie(copy))

    client.get("/logout")

    assert not is_signed_in(with_cookie(copy))
    assert is_signed_in(elsewhere)


def test_a_request_still_running_does_not_undo_the_logout(monkeypatch):
    client = sign_in(ADMIN)
    cookie = client.cookies["session"]
    list_prompts = llm_catalog.list_prompts

    def logout_meanwhile(session):
        with_cookie(cookie).get("/logout")
        return list_prompts(session)

    monkeypatch.setattr(llm_catalog, "list_prompts", logout_meanwhile)
    assert client.get("/backend/prompts").status_code == 200

    assert "session" not in client.cookies
    assert not is_signed_in(with_cookie(cookie))


def test_an_entra_session_ends_at_the_logout_too(monkeypatch, entra_app):
    token = {"access_token": "x"}
    msal_app = SimpleNamespace(acquire_token_by_authorization_code=lambda **_: token)
    graph = SimpleNamespace(json=lambda: {"mail": ADMIN, "displayName": "Admin"})
    monkeypatch.setattr(auth, "_build_msal_app", lambda _: msal_app)
    monkeypatch.setattr(auth.requests, "get", lambda *_, **__: graph)
    session = {}
    request = Request({
        "type": "http", "headers": [], "query_string": b"code=x", "session": session, "app": entra_app,
    })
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
