import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from oceens.llm import ask_model, ping_generation

PROMPT = "Résume : le campus est agréable."


class ProviderStub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        received = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append((self.path, json.loads(received)))
        status, answer = self.server.answer
        body = (answer if isinstance(answer, str) else json.dumps(answer)).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def running_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProviderStub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.fixture
def server(running_server):
    running_server.received = []
    return running_server


def provider(server, api_type):
    return SimpleNamespace(
        name="Essai", api_type=api_type, api_key_env=None,
        base_url=f"http://127.0.0.1:{server.server_port}",
    )


def nested(message, **fields):
    return {"error": {"message": message, **fields}}


def mistral(message, **fields):
    return {"object": "error", "message": message, "param": None, **fields}


def anthropic(kind, message):
    return {"type": "error", "error": {"type": kind, "message": message}}


REFUSALS = [
    ("openai-quota", "openai", 429, nested(
        "You exceeded your current quota, please check your plan and billing details.",
        type="insufficient_quota", param=None, code="insufficient_quota"), "quota"),
    ("openai-rate-limit", "openai", 429, nested(
        "Rate limit reached for gpt-4o-mini on requests per min (RPM): Limit 3, Used 3.",
        type="requests", param=None, code="rate_limit_exceeded"), "rate_limit"),
    ("openai-key", "openai", 401, nested(
        "Incorrect API key provided.",
        type="invalid_request_error", param=None, code="invalid_api_key"), "auth"),
    ("openai-model", "openai", 404, nested(
        "The model `gpt-9` does not exist or you do not have access to it.",
        type="invalid_request_error", param=None, code="model_not_found"), "model"),
    ("openai-server", "openai", 500, nested(
        "The server had an error while processing your request.",
        type="server_error", param=None, code=None), "server"),
    ("groq-rate-limit-naming-billing", "openai", 429, nested(
        "Rate limit reached for model `llama-3.3-70b-versatile` on tokens per day (TPD). "
        "Need more tokens? Upgrade at https://console.groq.com/settings/billing",
        type="tokens", code="rate_limit_exceeded"), "rate_limit"),
    ("rate-limit-saying-current-quota", "openai", 429, nested(
        "You exceeded your current quota of requests per minute, retry in 12 s.",
        type="requests", code="rate_limit_exceeded"), "rate_limit"),
    ("groq-key", "openai", 401, nested(
        "Invalid API Key", type="invalid_request_error", code="invalid_api_key"), "auth"),
    ("mistral-rate-limit", "openai", 429, mistral(
        "Requests rate limit exceeded", type="rate_limited", code="1300"), "rate_limit"),
    ("mistral-rate-limit-saying-quota", "openai", 429, {
        "message": "Request quota per second reached"}, "rate_limit"),
    ("mistral-key", "openai", 401, {"message": "Unauthorized", "request_id": "abc"}, "auth"),
    ("mistral-server", "openai", 503, mistral(
        "Service unavailable.", type="internal_server_error", code="3000"), "server"),
    ("anthropic-credit", "anthropic", 400, anthropic(
        "invalid_request_error",
        "Your credit balance is too low to access the Anthropic API. "
        "Please go to Plans & Billing to upgrade or purchase credits."), "quota"),
    ("anthropic-rate-limit", "anthropic", 429, anthropic(
        "rate_limit_error", "This request would exceed your organization's rate limit."), "rate_limit"),
    ("anthropic-overloaded", "anthropic", 529, anthropic("overloaded_error", "Overloaded"), "rate_limit"),
    ("anthropic-key", "anthropic", 401, anthropic("authentication_error", "invalid x-api-key"), "auth"),
    ("anthropic-model", "anthropic", 404, anthropic("not_found_error", "model: claude-9"), "model"),
    ("anthropic-server", "anthropic", 500, anthropic("api_error", "Internal server error"), "server"),
    ("ollama-model", "ollama", 404, {"error": "model 'gemma9' not found"}, "model"),
    ("ollama-server", "ollama", 500, {"error": "llama runner process has terminated"}, "server"),
    ("vllm-key", "openai", 401, {"detail": "Not authenticated"}, "auth"),
    ("vllm-request", "openai", 422, {"detail": "Field required"}, "unknown"),
    ("proxy-server", "openai", 502, "Bad Gateway", "server"),
    ("402-json", "openai", 402, {"message": "Denied"}, "quota"),
    ("402-text", "ollama", 402, "Denied", "quota"),
    ("402-key-code", "anthropic", 402, anthropic("permission_error", "Denied"), "quota"),
]


def message_of(answer):
    if isinstance(answer, str):
        return answer
    error = answer.get("error")
    if isinstance(error, dict):
        return error["message"]
    return error or answer.get("message") or answer["detail"]


@pytest.mark.parametrize(
    "api_type, status, answer, kind",
    [refusal[1:] for refusal in REFUSALS],
    ids=[refusal[0] for refusal in REFUSALS],
)
def test_a_providers_refusal_is_named_and_its_message_shown(server, api_type, status, answer, kind):
    server.answer = status, answer
    ok, found, text = ping_generation(provider(server, api_type), "modele")
    assert (ok, found) == (False, kind)
    assert f"HTTP {status}" in text
    assert f"Détail : {message_of(answer)}"[:200] in text


@pytest.mark.parametrize("api_type, answer, path, sent", [
    ("openai", {"choices": [{"message": {"content": "Bien."}}]}, "/v1/chat/completions", {
        "model": "modele", "messages": [{"role": "user", "content": PROMPT}], "stream": False,
    }),
    ("anthropic", {"content": [{"type": "text", "text": "Bien."}]}, "/v1/messages", {
        "model": "modele", "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": 4096, "temperature": 0,
    }),
    ("ollama", {"response": "Bien."}, "/api/generate", {
        "model": "modele", "prompt": PROMPT, "stream": False, "options": {"seed": 42},
    }),
])
def test_only_ollama_is_sent_a_seed(server, api_type, answer, path, sent):
    server.answer = 200, answer
    text, _, status = ask_model(provider(server, api_type), "modele", PROMPT)
    assert (text, status) == ("Bien.", 200)
    assert server.received == [(path, sent)]
