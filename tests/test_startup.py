import os
import subprocess
import sys

from tests.sign_in_configurations import ENTRA

PROBE = """
import threading, time
import requests, uvicorn

server = uvicorn.Server(uvicorn.Config("oceens.main:app", host="127.0.0.1", port=0))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.05)
port = server.servers[0].sockets[0].getsockname()[1]
answers = [
    requests.get(f"http://127.0.0.1:{port}{path}", allow_redirects=False).status_code
    for path in ("/", "/dev/login")
]
print("RESULT", *answers)
"""

SETTINGS = (*ENTRA, "AUTH_MODE", "DEV_LOGIN_KEY", "ALLOWED_DOMAINS", "REDIRECT_URI")


def start(tmp_path, code, **settings):
    inherited = {name: value for name, value in os.environ.items() if name not in SETTINGS}
    return subprocess.run(
        [sys.executable, "-c", code],
        env={
            **inherited, "LOCAL_DATABASE_DIR": str(tmp_path), "PYTHON_DOTENV_DISABLED": "1", **settings,
        },
        capture_output=True, text=True, timeout=120,
    )


def test_the_application_starts_under_entra_when_auth_mode_is_unset(tmp_path):
    result = start(tmp_path, PROBE, **ENTRA)

    assert result.returncode == 0, result.stderr
    assert "RESULT 200 404" in result.stdout.splitlines()


def test_an_invalid_auth_mode_stops_startup(tmp_path):
    result = start(tmp_path, "import oceens.main", AUTH_MODE="staging")

    assert result.returncode == 1
    assert "INVALID AUTH_MODE 'staging'" in result.stderr
