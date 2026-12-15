"""Le journal d'accès part à PostHog Logs, sans jamais la query string.

Sous Entra, le retour de connexion est une requête
`/auth/callback?code=…&state=…` : sa ligne ne doit pas emporter le code, quel
que soit le logger qui l'écrit. Un serveur local tient lieu d'hôte PostHog.
"""

import gzip
import logging
import logging.config
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from uvicorn.config import LOGGING_CONFIG

from oceens import production_signals

CODE = "0.AXkA-secret-sign-in-code"
STATE = "secret-state"
CALLBACK = f"/auth/callback?code={CODE}&state={STATE}"
LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "some.library")


class RecordingLogs(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        if self.path == production_signals.LOGS_PATH:
            self.server.received.append(body)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture
def sent_logs(monkeypatch):
    """Branche les signaux comme sous uvicorn ; rend ce que PostHog Logs a reçu."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingLogs)
    server.received = []
    threading.Thread(target=server.serve_forever, daemon=True).start()

    before = {
        name: (logger.handlers[:], logger.level, logger.propagate)
        for name in LOGGERS
        for logger in [logging.getLogger(name)]
    }
    logging.config.dictConfig(LOGGING_CONFIG)
    logging.getLogger().setLevel(logging.INFO)
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "phc_test")
    monkeypatch.setenv("POSTHOG_HOST", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("POSTHOG_ENVIRONMENT", "test")
    signals = production_signals.start("oceens")

    def flush():
        signals.shutdown()
        return b"".join(server.received).decode("utf-8", "replace")

    yield flush

    for name, (handlers, level, propagate) in before.items():
        logger = logging.getLogger(name)
        logger.handlers[:] = handlers
        logger.setLevel(level)
        logger.propagate = propagate
    server.shutdown()


def log_access(path):
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", path, "1.1", 302
    )


def assert_redacted(sent):
    assert CODE not in sent
    assert STATE not in sent


def test_a_request_line_reaches_posthog_logs(sent_logs):
    log_access("/api/surveys/1/visualisation")
    assert '"GET /api/surveys/1/visualisation HTTP/1.1" 302' in sent_logs()


def test_the_access_log_drops_the_query_string(sent_logs):
    log_access(CALLBACK)
    sent = sent_logs()
    assert '"GET /auth/callback?[redacted] HTTP/1.1" 302' in sent
    assert_redacted(sent)


@pytest.mark.parametrize("name", LOGGERS)
def test_any_logger_drops_the_query_string(sent_logs, name):
    logging.getLogger(name).warning("échec sur %s", f"https://oceens.epf.fr{CALLBACK}")
    sent = sent_logs()
    assert "https://oceens.epf.fr/auth/callback?[redacted]" in sent
    assert_redacted(sent)


def test_an_exception_and_extra_fields_drop_the_query_string(sent_logs):
    try:
        raise ValueError(f"bad redirect {CALLBACK}")
    except ValueError:
        logging.getLogger("uvicorn.error").exception(
            "Exception in ASGI application", extra={"target": CALLBACK}
        )
    sent = sent_logs()
    assert "bad redirect /auth/callback?[redacted]" in sent
    assert_redacted(sent)


def test_a_message_that_is_not_text_drops_the_query_string(sent_logs):
    logging.getLogger("some.library").warning({"url": CALLBACK, "tries": [CALLBACK]})
    assert_redacted(sent_logs())


def test_a_question_mark_in_a_sentence_is_kept(sent_logs):
    logging.getLogger("uvicorn").warning("Modèle inconnu ? Voir la page LLM")
    assert "Modèle inconnu ? Voir la page LLM" in sent_logs()
