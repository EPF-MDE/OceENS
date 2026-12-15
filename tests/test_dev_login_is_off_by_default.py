"""Sans `AUTH_MODE`, l'authentification est Entra et `/dev/login` n'existe pas.

`AUTH_MODE` est lu à l'import de `oceens.core.auth` : chaque cas tourne donc
dans un processus neuf, sur une base temporaire.
"""

import os
import subprocess
import sys

import pytest

PROBE = """
import threading, time
import requests, uvicorn
from oceens.core.auth import AUTH_MODE
from oceens.main import app

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.05)
port = server.servers[0].sockets[0].getsockname()[1]
url = f"http://127.0.0.1:{port}/dev/login"
get = requests.get(url, allow_redirects=False)
post = requests.post(url, data={"email": "antoine.gademer@epf.fr"}, allow_redirects=False)
print("RESULT", AUTH_MODE, get.status_code, post.status_code)
"""


def probe(tmp_path, auth_mode):
    env = {name: value for name, value in os.environ.items() if name != "AUTH_MODE"}
    env |= {
        "LOCAL_DATABASE_DIR": str(tmp_path),
        "ENTRA_CLIENT_ID": "test-client",
        "ENTRA_CLIENT_SECRET": "test-secret",
        "ENTRA_TENANT_ID": "test-tenant",
        "SECRET_KEY": "test-key",
        # Le .env du développeur ne doit pas répondre à la place du défaut.
        "PYTHON_DOTENV_DISABLED": "1",
    }
    if auth_mode is not None:
        env["AUTH_MODE"] = auth_mode
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return next(line for line in result.stdout.splitlines() if line.startswith("RESULT"))


@pytest.mark.parametrize("auth_mode", [None, "", "entra"])
def test_dev_login_answers_404_under_entra(tmp_path, auth_mode):
    assert probe(tmp_path, auth_mode) == "RESULT entra 404 404"
