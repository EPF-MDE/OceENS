import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import Request

from oceens import llm_catalog
from oceens.core import auth
from oceens.main import create_app
from tests import seeded_app
from tests.seeded_app import ADMIN, LEA, Client, redirect, seeded_database, sign_in
from tests.sign_in_configurations import ENTRA


LEA_HOME = (307, "/dashboard/student")


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


@pytest.fixture
def entra_app():
    return create_app(auth.read_sign_in_settings({**ENTRA, "ALLOWED_DOMAINS": "epf.fr"}))


@pytest.fixture
def entra(monkeypatch):
    monkeypatch.setattr(auth.SignInSettings, "https_only", False)
    settings = auth.read_sign_in_settings({**ENTRA, "ALLOWED_DOMAINS": "epf.fr,epfedu.fr"})
    monkeypatch.setattr(seeded_app, "app", create_app(settings))

    msal_app = SimpleNamespace(
        get_authorization_request_url=lambda state, **_: f"https://microsoft.test/?state={state}",
        acquire_token_by_authorization_code=lambda code, **_: {"access_token": code},
    )
    monkeypatch.setattr(auth, "_build_msal_app", lambda *_: msal_app)
    monkeypatch.setattr(auth.requests, "get", lambda _, headers: SimpleNamespace(
        json=lambda: {"mail": headers["Authorization"].removeprefix("Bearer "), "displayName": "Test"},
    ))


@pytest.fixture(params=["dev", "entra"])
def sign_in_as(request):
    if request.param == "dev":
        return lambda client, email: client.post("/dev/login", data={"email": email})
    request.getfixturevalue("entra")
    return entra_sign_in


def entra_sign_in(client, email):
    return entra_callback(client, email, entra_login(client))


def entra_login(client):
    return parse_qs(urlsplit(client.get("/login").headers["location"]).query)["state"][0]


def entra_callback(client, email, state):
    return client.get(f"/auth/callback?code={email}&state={state}")


def during_a_slow_request(client, monkeypatch, action):
    list_prompts = llm_catalog.list_prompts

    def act_meanwhile(session):
        action()
        return list_prompts(session)

    monkeypatch.setattr(llm_catalog, "list_prompts", act_meanwhile)
    assert client.get("/backend/prompts").status_code == 200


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

    during_a_slow_request(client, monkeypatch, lambda: client.get("/logout"))

    assert "session" not in client.cookies
    assert not is_signed_in(with_cookie(cookie))


def test_a_late_response_of_an_ended_session_leaves_the_next_sign_in_alone(monkeypatch, sign_in_as):
    client = Client()
    sign_in_as(client, ADMIN)

    def change_user():
        client.get("/logout")
        sign_in_as(client, LEA)

    during_a_slow_request(client, monkeypatch, change_user)

    assert redirect(client, "/") == LEA_HOME


def test_a_late_response_of_an_ended_session_keeps_the_entra_state(monkeypatch, entra):
    client = Client()
    entra_sign_in(client, ADMIN)

    def start_signing_in():
        client.get("/logout")
        entra_login(client)

    during_a_slow_request(client, monkeypatch, start_signing_in)

    assert entra_callback(client, LEA, "wrong").status_code == 400


def test_a_late_response_does_not_bring_back_the_user_replaced_by_a_sign_in(monkeypatch, sign_in_as):
    client = Client()
    sign_in_as(client, ADMIN)

    during_a_slow_request(client, monkeypatch, lambda: sign_in_as(client, LEA))

    assert redirect(client, "/") == LEA_HOME


def test_a_sign_in_ends_the_session_it_replaces(sign_in_as):
    client = Client()
    sign_in_as(client, ADMIN)
    copy = client.cookies["session"]
    assert is_signed_in(with_cookie(copy))

    sign_in_as(client, LEA)

    assert not is_signed_in(with_cookie(copy))
    assert redirect(client, "/") == LEA_HOME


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
