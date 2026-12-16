import json
import logging
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests
from markdown_it import MarkdownIt
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

from oceens import production_signals
from oceens import summaries_generator_daemon as daemon
from oceens.models import Answer, LLMProvider, Prompt, Submission, Summary

SURVEY_ID = 7
MODEL = "mistral-small-latest"
PROVIDER_FAILURE = {"object": "error", "message": "Internal server error"}
POSTHOG_SETTINGS = ("POSTHOG_PROJECT_TOKEN", "POSTHOG_HOST", "POSTHOG_ENVIRONMENT")


class Stub(ThreadingHTTPServer):
    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)
        self.received = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))


class FailingProvider(Handler):
    def do_GET(self):
        self.server.authorizations.append(self.headers.get("Authorization"))
        self.answer(200, {"data": [{"id": MODEL}]})

    def do_POST(self):
        prompt = json.loads(self.body())["messages"][0]["content"]
        status, reply = self.server.reply
        self.answer(status, reply(prompt))


class RecordingPostHog(Handler):
    def do_POST(self):
        body = self.body()
        if self.path.startswith("/batch"):
            self.server.received.extend(json.loads(body)["batch"])
        if self.path == production_signals.LOGS_PATH:
            self.server.logs.append(body)
        self.answer(200, {"status": 1})


@pytest.fixture
def provider_stub():
    server = Stub(FailingProvider)
    server.authorizations = []
    server.reply = 500, lambda prompt: PROVIDER_FAILURE
    yield server
    server.shutdown()


@pytest.fixture
def posthog_stub():
    server = Stub(RecordingPostHog)
    server.logs = []
    yield server
    server.shutdown()


@pytest.fixture
def session(provider_stub):
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            LLMProvider(
                provider_id=1,
                name="Mistral",
                api_type="openai",
                base_url=provider_stub.url,
                default_model=MODEL,
            )
        )
        session.add(Prompt(prompt_id=1, provider_id=1, prompt_text="{ANSWERS}"))
        session.add(Submission(submission_id=1, survey_id=SURVEY_ID))
        session.add(Answer(submission_id=1, question_id=1, value="Trop de TP."))
        session.add(
            Summary(
                summary_id=1,
                survey_id=SURVEY_ID,
                question_id=1,
                prompt_id=1,
                http_status=0,
            )
        )
        session.commit()
        yield session


@pytest.fixture
def signals(posthog_stub, monkeypatch):
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "phc_test")
    monkeypatch.setenv("POSTHOG_HOST", posthog_stub.url)
    monkeypatch.setenv("POSTHOG_ENVIRONMENT", "staging")
    hook = sys.excepthook
    signals = production_signals.start(daemon.DAEMON_NAME)
    yield signals
    signals.shutdown()
    sys.excepthook = hook


def work_on_the_summary(session, signals):
    summary_row = session.get(Summary, 1)
    with signals.process_context(daemon.DAEMON_NAME):
        daemon.work_on_summary(
            session, summary_row, requests.Session(), MarkdownIt(), {}, signals
        )
    return summary_row


def exceptions_received(posthog_stub, signals):
    signals.shutdown()
    return [e for e in posthog_stub.received if e["event"] == "$exception"]


def test_a_provider_failure_is_captured_as_the_daemon_with_its_survey(
    session, signals, posthog_stub
):
    work_on_the_summary(session, signals)

    [exception] = exceptions_received(posthog_stub, signals)
    assert exception["distinct_id"] == daemon.DAEMON_NAME
    properties = exception["properties"]
    assert properties["survey_id"] == SURVEY_ID
    assert properties["environment"] == "staging"
    assert "$process_person_profile" not in properties
    [raised] = properties["$exception_list"]
    assert raised["type"] == "ProviderError"
    assert "HTTP 500" in raised["value"]


def test_the_failure_is_still_logged_and_filed_as_before(session, signals, caplog):
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        summary_row = work_on_the_summary(session, signals)

    assert summary_row.http_status == 500
    assert summary_row.summary_text is None
    assert "HTTP 500" in summary_row.metadata_text
    [warning] = caplog.records
    assert warning.levelno == logging.WARNING
    assert "réponse vide (HTTP 500)" in warning.getMessage()
    assert "Internal server error" not in warning.getMessage()
    assert "Internal server error" in summary_row.metadata_text


def logs_received(posthog_stub):
    return b"".join(posthog_stub.logs).decode("utf-8", "replace")


@pytest.mark.parametrize("status, reply, kind", [
    (422, lambda prompt: {"detail": [{"msg": "Field required", "input": prompt}]}, "unknown"),
    (500, lambda prompt: {"error": f"cannot answer {prompt}"}, "server"),
    (200, lambda prompt: {"choices": [], "prompt": prompt}, "unknown"),
])
def test_a_reply_repeating_the_prompt_stays_on_the_server(
    session, signals, provider_stub, posthog_stub, status, reply, kind
):
    written = uuid.uuid4().hex
    session.get(Answer, 1).value = written
    provider_stub.reply = status, reply

    summary_row = work_on_the_summary(session, signals)

    [exception] = exceptions_received(posthog_stub, signals)
    logs = logs_received(posthog_stub)
    assert written not in json.dumps(exception)
    assert written not in logs
    [raised] = exception["properties"]["$exception_list"]
    for expected in ("Mistral", MODEL, f"HTTP {status}", kind):
        assert expected in raised["value"]
        assert expected in logs
    assert (written in summary_row.metadata_text) is (status != 200)


def logs_received_after_stop(posthog_stub, signals):
    signals.shutdown()
    return logs_received(posthog_stub)


def use_key(session, monkeypatch, value):
    monkeypatch.setenv("LLM_API_KEY", value)
    session.get(LLMProvider, 1).api_key_env = "LLM_API_KEY"


@pytest.mark.parametrize("ending", ["\r", "\r\n", " "])
def test_a_key_is_sent_without_the_end_of_its_line(
    session, signals, provider_stub, monkeypatch, ending
):
    key = uuid.uuid4().hex
    use_key(session, monkeypatch, key + ending)
    work_on_the_summary(session, signals)
    assert provider_stub.authorizations == [f"Bearer {key}"]


@pytest.mark.parametrize("inside", ["\r", "\n", "\x01", "\x7f"])
def test_a_key_holding_a_control_character_is_refused_and_never_written(
    session, signals, provider_stub, posthog_stub, monkeypatch, inside
):
    start, end = uuid.uuid4().hex, uuid.uuid4().hex
    use_key(session, monkeypatch, f"{start}{inside}{end}")

    summary_row = work_on_the_summary(session, signals)

    assert provider_stub.authorizations == []
    assert summary_row.http_status == daemon.STATUS_CONFIG_ERROR
    assert "LLM_API_KEY" in summary_row.metadata_text
    [exception] = exceptions_received(posthog_stub, signals)
    for written in (json.dumps(exception), logs_received(posthog_stub), summary_row.metadata_text):
        assert "LLM_API_KEY" in written
        assert start not in written
        assert end not in written


def test_an_unexpected_exception_is_captured_as_the_daemon_with_its_survey(
    session, signals, posthog_stub, monkeypatch
):
    def broken(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(daemon, "load_verbatims", broken)

    summary_row = work_on_the_summary(session, signals)

    assert summary_row.http_status == daemon.STATUS_CONFIG_ERROR
    [exception] = exceptions_received(posthog_stub, signals)
    assert exception["distinct_id"] == daemon.DAEMON_NAME
    assert exception["properties"]["survey_id"] == SURVEY_ID


def test_a_summary_that_could_not_be_saved_does_not_stop_the_daemon(
    session, signals, posthog_stub
):
    session.exec(text(
        "CREATE TRIGGER panne BEFORE UPDATE ON summaries WHEN NEW.metadata_text LIKE '%HTTP 500%' "
        "BEGIN SELECT RAISE(ABORT, 'panne'); END"
    ))
    session.commit()

    work_on_the_summary(session, signals)

    session.expire_all()
    saved = session.get(Summary, 1)
    assert saved.http_status == daemon.STATUS_CONFIG_ERROR
    assert saved.metadata_text == "Erreur interne pendant la génération."
    assert "Erreur inattendue sur la synthèse 1" in logs_received_after_stop(posthog_stub, signals)


def test_an_exception_that_kills_the_daemon_is_sent_once_as_the_daemon(
    signals, posthog_stub, capsys
):
    with pytest.raises(RuntimeError) as raised:
        with signals.process_context(daemon.DAEMON_NAME):
            raise RuntimeError("the daemon dies")
    sys.excepthook(raised.type, raised.value, raised.tb)

    [exception] = exceptions_received(posthog_stub, signals)
    assert exception["distinct_id"] == daemon.DAEMON_NAME
    assert "$process_person_profile" not in exception["properties"]


def test_without_posthog_settings_nothing_is_sent_and_the_failure_is_filed(
    session, posthog_stub, monkeypatch
):
    for name in POSTHOG_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(production_signals.posthog, "Posthog", None)
    signals = production_signals.start(daemon.DAEMON_NAME)

    summary_row = work_on_the_summary(session, signals)
    signals.shutdown()

    assert summary_row.http_status == 500
    assert posthog_stub.received == []


def test_the_daemon_refuses_an_invalid_sign_in_configuration(monkeypatch):
    started = []
    monkeypatch.setenv("AUTH_MODE", "staging")
    monkeypatch.setattr(production_signals, "start", started.append)
    monkeypatch.setattr(daemon, "run", started.append)
    monkeypatch.setattr(daemon.atexit, "register", started.append)

    with pytest.raises(SystemExit) as refusal:
        daemon.main()

    assert refusal.value.code == 1
    assert started == []
