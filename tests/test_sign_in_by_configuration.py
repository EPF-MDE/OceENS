import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from oceens.core.auth import SESSION_IDLE_SECONDS, read_sign_in_settings
from oceens.main import create_app
from tests.seeded_app import ADMIN, seeded_database
from tests.sign_in_configurations import DEV, ENTRA

SIGNED_IN = (303, "/", "session")
REFUSED_KEY = (401, None, "")
REFUSED_DOMAIN = (403, None, "")


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


def client_of(configuration):
    app = create_app(read_sign_in_settings(configuration))
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def sign_in(client, email, **fields):
    answer = client.post("/dev/login", data={"email": email, **fields})
    cookie = answer.headers.get("set-cookie", "").split("=")[0]
    return answer.status_code, answer.headers.get("location"), cookie


def test_two_applications_of_one_process_each_follow_their_own_settings():
    dev, entra = client_of(DEV), client_of(ENTRA)

    assert dev.get("/dev/login").status_code == 200
    assert entra.get("/dev/login").status_code == 404
    assert "Mode développement" in dev.get("/").text
    assert "Mode développement" not in entra.get("/").text


@pytest.mark.parametrize("mode", [{}, {"AUTH_MODE": ""}, {"AUTH_MODE": "entra"}])
def test_dev_login_answers_404_under_entra(mode):
    client = client_of({**ENTRA, **mode})

    assert client.get("/dev/login").status_code == 404
    assert sign_in(client, ADMIN) == (404, None, "")


def test_entra_sends_the_browser_to_its_own_tenant(monkeypatch):
    asked = []
    monkeypatch.setattr(
        "oceens.core.auth.msal.ConfidentialClientApplication",
        lambda client_id, **options: asked.append((client_id, options)) or MicrosoftStub(),
    )
    client = client_of({**ENTRA, "REDIRECT_URI": "https://oceens.test/auth/callback"})

    assert client.get("/login").headers["location"] == "https://oceens.test/auth/callback"
    assert asked == [("test-client", {
        "authority": "https://login.microsoftonline.com/test-tenant",
        "client_credential": "test-secret",
    })]


class MicrosoftStub:
    def get_authorization_request_url(self, scopes, state, redirect_uri):
        return redirect_uri


def test_dev_login_key_must_match():
    client = client_of({**DEV, "DEV_LOGIN_KEY": "the-key"})

    assert "accès ouvert à tous" not in client.get("/").text
    assert sign_in(client, ADMIN, key="not-the-key") == REFUSED_KEY
    assert sign_in(client, ADMIN) == REFUSED_KEY
    assert sign_in(client, ADMIN, key="the-key") == SIGNED_IN


def test_dev_allows_epf_domains_when_allowed_domains_is_unset():
    client = client_of(DEV)

    assert "accès ouvert à tous" in client.get("/").text
    assert sign_in(client, "someone@example.com") == REFUSED_DOMAIN
    assert sign_in(client, "antoine.gademer@epf.fr") == SIGNED_IN
    assert sign_in(client, "jeanne.martin@epfedu.fr") == SIGNED_IN


def test_allowed_domains_decide_who_signs_in_and_who_can_be_added():
    client = client_of({**DEV, "ALLOWED_DOMAINS": "epf.fr"})
    assert sign_in(client, "jeanne.martin@epfedu.fr") == REFUSED_DOMAIN
    assert sign_in(client, ADMIN) == SIGNED_IN

    assert client.post("/api/users", json={"email": "new@epfedu.fr"}).status_code == 422
    assert client.post("/api/users", json={"email": "new@epf.fr"}).status_code == 200
    students = "/api/surveys/2/students"
    assert client.post(students, json={"emails": ["other@epfedu.fr"]}).status_code == 422
    assert client.post(students, json={"emails": ["other@epf.fr"]}).status_code == 200


@pytest.mark.parametrize("configuration, secure", [
    ({**DEV, "SECRET_KEY": "test-key"}, False), (ENTRA, True),
])
def test_a_session_idle_for_six_hours_ends(monkeypatch, configuration, secure):
    now = [1_800_000_000]
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: now[0])
    dev = client_of({**DEV, "SECRET_KEY": "test-key"})
    assert sign_in(dev, ADMIN) == SIGNED_IN
    client = client_of(configuration)
    cookie = dev.cookies["session"]

    for _ in range(2):
        now[0] += SESSION_IDLE_SECONDS - 60
        answer = client.get("/", headers={"Cookie": f"session={cookie}"})
        assert answer.status_code == 307
        assert "max-age=21600" in answer.headers["set-cookie"].lower()
        assert ("secure" in answer.headers["set-cookie"].lower()) == secure
        cookie = client.cookies["session"]
        client.cookies.clear()

    now[0] += SESSION_IDLE_SECONDS + 1
    assert client.get("/", headers={"Cookie": f"session={cookie}"}).status_code == 200
