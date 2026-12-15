"""La clé d'un fournisseur : quand elle est là, et quel nom peut la porter.

La page d'administration et les appels au fournisseur suivent la même règle.
L'application tourne ici en `AUTH_MODE=dev`, sur la base temporaire de
`conftest.py`.
"""

import re
import threading
import time
from types import SimpleNamespace

import pytest
import requests
from sqlmodel import Session, select
import uvicorn

from oceens.llm import has_api_key, is_allowed_api_key_env


@pytest.fixture(scope="module")
def admin():
    """Une session HTTP d'administrateur, et l'adresse de l'application."""
    from oceens.core.database import engine
    from oceens.main import app
    from oceens.models import Role, User

    # Sans `log_config`, uvicorn garde les logs que les autres tests observent.
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "l'application n'a pas démarré"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    with Session(engine) as session:
        email = session.exec(
            select(User.mail).join(Role, Role.user_id == User.user_id).where(Role.role == "admin")
        ).first()
    http = requests.Session()
    base = f"http://127.0.0.1:{port}"
    assert http.post(f"{base}/dev/login", data={"email": email}).ok
    yield http, base
    server.should_exit = True
    thread.join(timeout=10)


def key_badges(admin):
    http, base = admin
    page = http.get(f"{base}/backend/providers")
    assert page.url == f"{base}/backend/providers"
    return re.findall(r">(présente|absente)<", page.text)


def submit_provider(admin, api_key_env):
    http, base = admin
    return http.post(
        f"{base}/backend/providers/create",
        data={
            "name": f"Essai {api_key_env}", "api_type": "openai",
            "base_url": "http://127.0.0.1:9", "api_key_env": api_key_env,
        },
        allow_redirects=False,
    )


@pytest.mark.parametrize("value, badge", [("a-key", "présente"), ("", "absente")])
def test_the_provider_page_says_whether_the_key_is_set(admin, monkeypatch, value, badge):
    monkeypatch.setenv("LLM_API_KEY", value)
    assert key_badges(admin) == [badge]


@pytest.mark.parametrize("name", ["LLM_", "_API_KEY", "LLM_KEY ", "openai_api_key", "SECRET_KEY"])
def test_the_form_refuses_a_name_no_call_would_accept(admin, name):
    answer = submit_provider(admin, name)
    assert answer.status_code == 400
    assert "Nom de variable refusé" in answer.text


@pytest.mark.parametrize("value, expected", [
    ("a-key", True), ("a-key\r", True), ("a\rkey", False), (" ", False), ("", False), (None, False),
])
def test_an_empty_key_is_a_missing_key(monkeypatch, value, expected):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    if value is not None:
        monkeypatch.setenv("LLM_API_KEY", value)
    assert has_api_key(SimpleNamespace(api_key_env="LLM_API_KEY")) is expected


def test_a_provider_without_key_variable_has_no_key():
    assert not has_api_key(SimpleNamespace(api_key_env=None))


@pytest.mark.parametrize("name, allowed", [
    ("LLM_API_KEY", True),
    ("OPENAI_API_KEY", True),
    ("LLM_", False),
    ("_API_KEY", False),
    ("LLM_KEY ", False),
    ("LLM_KEY\n", False),
    ("openai_api_key", False),
    ("SECRET_KEY", False),
    ("ENTRA_CLIENT_SECRET", False),
    ("", False),
    (None, False),
])
def test_a_key_variable_starts_with_llm_or_ends_with_api_key(name, allowed):
    assert is_allowed_api_key_env(name) is allowed
