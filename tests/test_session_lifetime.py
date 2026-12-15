"""Une session inutilisée pendant 6 heures est finie ; une session utilisée reste ouverte.

L'horloge est celle qui date le cookie de session (`itsdangerous`), avancée à
la main. `AUTH_MODE` est lu à l'import : chaque mode tourne dans un processus neuf.
"""

import os
import subprocess
import sys

import pytest

PROBE = """
import base64, json, os, threading, time
import itsdangerous, requests, uvicorn

now = [1_800_000_000]
itsdangerous.TimestampSigner.get_timestamp = lambda self: now[0]

from oceens.core.auth import AUTH_MODE
from oceens.main import app

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.05)
port = server.servers[0].sockets[0].getsockname()[1]
base = f"http://127.0.0.1:{port}"
user = {"name": "Antoine Gademer", "email": "antoine.gademer@epf.fr"}

if AUTH_MODE == "dev":
    response = requests.post(f"{base}/dev/login", data={"email": user["email"]}, allow_redirects=False)
    set_cookie = response.headers["set-cookie"]
else:
    # Sans Microsoft, la session est celle que /auth/callback poserait.
    payload = base64.b64encode(json.dumps({"user": user}).encode())
    set_cookie = "session=" + itsdangerous.TimestampSigner(os.environ["SECRET_KEY"]).sign(payload).decode()
def home_after(seconds, cookie):
    # Le cookie est renvoyé à la main : `Secure` en entra, sur un serveur en http.
    now[0] += seconds
    response = requests.get(f"{base}/", headers={"Cookie": cookie.split(";")[0]}, allow_redirects=False)
    return response.status_code, response.headers.get("set-cookie", cookie)

SIX_HOURS = 6 * 60 * 60
statuses = []
cookie = renewed = set_cookie
for idle in (SIX_HOURS - 60, SIX_HOURS - 60, SIX_HOURS + 1):
    status, cookie = home_after(idle, cookie)
    statuses.append(status)
    if status == 307:
        renewed = cookie
max_age = next(
    (part.split("=")[1] for part in renewed.split("; ") if part.lower().startswith("max-age=")),
    None,
)
print("RESULT", AUTH_MODE, max_age, *statuses)
"""


def probe(tmp_path, auth_mode):
    env = {name: value for name, value in os.environ.items() if name != "AUTH_MODE"}
    env |= {
        "AUTH_MODE": auth_mode,
        "LOCAL_DATABASE_DIR": str(tmp_path),
        "ENTRA_CLIENT_ID": "test-client",
        "ENTRA_CLIENT_SECRET": "test-secret",
        "ENTRA_TENANT_ID": "test-tenant",
        "SECRET_KEY": "test-key",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return next(line for line in result.stdout.splitlines() if line.startswith("RESULT"))


@pytest.mark.parametrize("auth_mode", ["dev", "entra"])
def test_a_session_idle_for_six_hours_ends(tmp_path, auth_mode):
    # Connecté : `/` redirige vers le dashboard (307). Fini : `/` montre la connexion (200).
    # Deux visites à 5 h 59 d'intervalle gardent la session, 11 h 58 après la connexion.
    assert probe(tmp_path, auth_mode) == f"RESULT {auth_mode} 21600 307 307 200"
