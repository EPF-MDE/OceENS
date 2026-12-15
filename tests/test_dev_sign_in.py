"""La connexion de développement : sa clé, ses domaines, et le mode qui l'active.

`AUTH_MODE`, `DEV_LOGIN_KEY` et `ALLOWED_DOMAINS` sont lus à l'import de
`oceens.core.auth` : chaque réglage tourne donc dans un processus neuf, sur une
base temporaire, comme dans `test_dev_login_is_off_by_default.py`.
"""

import json
import os
import subprocess
import sys

PROBE = """
import json, os, threading, time
import requests, uvicorn
from oceens.main import app

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.05)
port = server.servers[0].sockets[0].getsockname()[1]
results = []
for method, path, data in json.loads(os.environ["PROBE_REQUESTS"]):
    response = requests.request(
        method, f"http://127.0.0.1:{port}{path}", data=data, allow_redirects=False
    )
    results.append([
        response.status_code,
        response.headers.get("location"),
        response.headers.get("set-cookie", "").split("=")[0],
    ])
print("RESULT", json.dumps(results))
"""

# Lus par `oceens.core.auth` : aucun ne doit venir de l'environnement du développeur.
READ_AT_IMPORT = (
    "AUTH_MODE", "DEV_LOGIN_KEY", "ALLOWED_DOMAINS", "SECRET_KEY",
    "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "ENTRA_TENANT_ID",
)


def environment(tmp_path, **settings):
    env = {name: value for name, value in os.environ.items() if name not in READ_AT_IMPORT}
    env |= {
        "LOCAL_DATABASE_DIR": str(tmp_path),
        "PYTHON_DOTENV_DISABLED": "1",
        **settings,
    }
    return env


def probe(tmp_path, requests, **settings):
    """Démarre l'application avec `settings` et renvoie, pour chaque requête,
    son statut, sa redirection et le nom du cookie posé."""
    env = environment(tmp_path, **settings, PROBE_REQUESTS=json.dumps(requests))
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    line = next(line for line in result.stdout.splitlines() if line.startswith("RESULT"))
    return [tuple(answer) for answer in json.loads(line.removeprefix("RESULT "))]


def sign_in(email, **fields):
    return ["POST", "/dev/login", {"email": email, **fields}]


SIGNED_IN = (303, "/", "session")


def test_dev_mode_starts_without_entra_settings(tmp_path):
    # `environment` ôte les ENTRA_* et SECRET_KEY : en entra, le démarrage s'arrêterait.
    assert probe(tmp_path, [["GET", "/dev/login", None]], AUTH_MODE="dev") == [
        (200, None, ""),
    ]


def test_dev_login_key_must_match(tmp_path):
    answers = probe(
        tmp_path,
        [
            sign_in("antoine.gademer@epf.fr", key="the-key"),
            sign_in("antoine.gademer@epf.fr", key="not-the-key"),
            sign_in("antoine.gademer@epf.fr"),
        ],
        AUTH_MODE="dev", DEV_LOGIN_KEY="the-key",
    )
    assert answers == [SIGNED_IN, (401, None, ""), (401, None, "")]


def test_dev_allows_epf_domains_when_allowed_domains_is_unset(tmp_path):
    answers = probe(
        tmp_path,
        [
            sign_in("antoine.gademer@epf.fr"),
            sign_in("jeanne.martin@epfedu.fr"),
            sign_in("someone@example.com"),
        ],
        AUTH_MODE="dev",
    )
    assert answers == [SIGNED_IN, SIGNED_IN, (403, None, "")]


def test_dev_refuses_a_domain_outside_allowed_domains(tmp_path):
    answers = probe(
        tmp_path,
        [sign_in("someone@example.com"), sign_in("antoine.gademer@epf.fr")],
        AUTH_MODE="dev", ALLOWED_DOMAINS="example.com",
    )
    assert answers == [SIGNED_IN, (403, None, "")]


def test_an_invalid_auth_mode_stops_startup(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", "import oceens.main"],
        env=environment(tmp_path, AUTH_MODE="staging"),
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 1
    assert "INVALID AUTH_MODE 'staging'" in result.stderr
