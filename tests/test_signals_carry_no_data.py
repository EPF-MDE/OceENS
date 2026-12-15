import logging
import sys
import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from oceens import production_signals
from oceens.core.database import create_db_and_tables, engine
from oceens.models import Answer, User
from tests.test_daemon_production_signals import Handler, Stub


class RecordingEverything(Handler):
    def do_POST(self):
        kind = "logs" if self.path == production_signals.LOGS_PATH else "errors"
        self.server.received.append((kind, self.body()))
        self.answer(200, {"status": 1})


@pytest.fixture
def sent(monkeypatch):
    server = Stub(RecordingEverything)
    monkeypatch.setenv("POSTHOG_PROJECT_TOKEN", "phc_test")
    monkeypatch.setenv("POSTHOG_HOST", server.url)
    monkeypatch.setenv("POSTHOG_ENVIRONMENT", "test")
    hook = sys.excepthook
    signals = production_signals.start("oceens")

    def flush():
        signals.shutdown()
        return {
            kind: b"".join(body for sort, body in server.received if sort == kind).decode("utf-8", "replace")
            for kind in ("logs", "errors")
        }

    flush.signals = signals
    yield flush
    signals.shutdown()
    sys.excepthook = hook
    server.shutdown()


@pytest.mark.parametrize("make_row", [
    lambda value: User(user_id=987001, mail=value),
    lambda value: Answer(answer_id=987001, submission_id=1, question_id=1, value=value),
], ids=["address", "answer"])
def test_a_database_error_is_sent_without_the_values_of_the_row(sent, make_row):
    create_db_and_tables()
    value = uuid.uuid4().hex
    with Session(engine) as session:
        session.add(make_row(uuid.uuid4().hex))
        session.flush()
        session.expunge_all()
        session.add(make_row(value))
        with pytest.raises(IntegrityError) as raised:
            session.flush()
    logging.getLogger("uvicorn.error").error("Échec", exc_info=raised.value)
    sent.signals.report(raised.value)

    for received in sent().values():
        assert "UNIQUE constraint failed" in received
        assert value not in received


def test_an_error_report_drops_the_query_string(sent):
    code = uuid.uuid4().hex
    for send in (
        sent.signals.report,
        lambda error: sys.excepthook(type(error), error, error.__traceback__),
    ):
        try:
            raise ValueError(f"bad redirect /auth/callback?code={code}")
        except ValueError as error:
            send(error)

    errors = sent()["errors"]
    assert errors.count('"value": "bad redirect /auth/callback?[redacted]"') == 2
    assert code not in errors
