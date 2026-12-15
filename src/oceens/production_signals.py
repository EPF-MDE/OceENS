from collections.abc import Mapping
from contextlib import contextmanager, nullcontext
import logging
import os
import re

import posthog
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler, LogRecordProcessor
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource

from oceens.core.auth import get_current_user

LOGS_PATH = "/i/v1/logs"

SERVICE_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")

QUERY_STRING = re.compile(r"""(?<=\S)\?[^\s"'<>]+""")


def _redact(value):
    if isinstance(value, str):
        return QUERY_STRING.sub("?[redacted]", value)
    if isinstance(value, Mapping):
        return {_redact(key): _redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


class QueryStringRedactor(LogRecordProcessor):
    def on_emit(self, log_record):
        record = log_record.log_record
        record.body = _redact(record.body)
        record.attributes = _redact(record.attributes)

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=30000):
        return True


class ProductionSignals:
    def __init__(self, client=None, logger_provider=None, handler=None, loggers=()):
        self._client = client
        self._logger_provider = logger_provider
        self._handler = handler
        self._loggers = loggers

    def request_context(self, request):
        if self._client is None:
            return nullcontext()
        return self._identified_context(request)

    @contextmanager
    def _identified_context(self, request):
        with posthog.new_context(client=self._client):
            email = (get_current_user(request) or {}).get("email")
            if email:
                posthog.identify_context(email)
            yield

    def process_context(self, distinct_id):
        if self._client is None:
            return nullcontext()
        return self._named_context(distinct_id)

    @contextmanager
    def _named_context(self, distinct_id):
        with posthog.new_context(client=self._client):
            posthog.identify_context(distinct_id)
            yield

    def work_context(self, **properties):
        if self._client is None:
            return nullcontext()
        return self._tagged_context(properties)

    @contextmanager
    def _tagged_context(self, properties):
        with posthog.new_context(client=self._client):
            for name, value in properties.items():
                posthog.tag(name, value)
            yield

    def report(self, exception):
        if self._client is None:
            return
        self._client.capture_exception(exception)

    def shutdown(self):
        if self._client is None:
            return
        for logger in self._loggers:
            logger.removeHandler(self._handler)
        self._logger_provider.shutdown()
        self._client.shutdown()


def read_settings():
    token = os.environ.get("POSTHOG_PROJECT_TOKEN", "").strip()
    if not token:
        return None
    host = os.environ.get("POSTHOG_HOST", "").strip().rstrip("/")
    if not host:
        raise ValueError("POSTHOG_HOST missing")
    environment = os.environ.get("POSTHOG_ENVIRONMENT", "").strip()
    if not environment:
        raise ValueError("POSTHOG_ENVIRONMENT missing")
    return token, host, environment


def start(service_name):
    settings = read_settings()
    if settings is None:
        return ProductionSignals()
    token, host, environment = settings

    client = posthog.Posthog(
        token,
        host=host,
        enable_exception_autocapture=True,
        super_properties={"environment": environment},
        before_send=_redact,
    )

    logger_provider = LoggerProvider(
        resource=Resource.create(
            {"service.name": service_name, "deployment.environment": environment}
        )
    )
    logger_provider.add_log_record_processor(QueryStringRedactor())
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(
                endpoint=host + LOGS_PATH,
                headers={"Authorization": f"Bearer {token}"},
            )
        )
    )
    handler = LoggingHandler(logger_provider=logger_provider)

    loggers = [logging.getLogger()] + [
        logger
        for logger in map(logging.getLogger, SERVICE_LOGGERS)
        if not logger.propagate
    ]
    for logger in loggers:
        logger.addHandler(handler)

    return ProductionSignals(client, logger_provider, handler, loggers)
