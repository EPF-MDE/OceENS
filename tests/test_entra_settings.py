import pytest

from oceens.core import auth
from oceens.core.auth import read_sign_in_settings
from tests.sign_in_configurations import ENTRA


@pytest.fixture
def critical_lines(monkeypatch):
    lines = []
    monkeypatch.setattr(auth.logger, "critical", lines.append)
    return lines


def test_the_entra_settings_are_enough():
    assert read_sign_in_settings(ENTRA).mode == "entra"


@pytest.mark.parametrize("name, message", [
    ("ENTRA_CLIENT_ID", "MISSING ENTRA INFO. Please check .env"),
    ("ENTRA_CLIENT_SECRET", "MISSING ENTRA INFO. Please check .env"),
    ("ENTRA_TENANT_ID", "MISSING ENTRA INFO. Please check .env"),
    ("SECRET_KEY", "MISSING SECRET_KEY. Required with AUTH_MODE=entra, please check .env"),
])
def test_an_empty_entra_setting_is_refused(critical_lines, name, message):
    with pytest.raises(SystemExit) as refusal:
        read_sign_in_settings({**ENTRA, name: ""})

    assert refusal.value.code == 1
    assert critical_lines == [message]


def test_an_unknown_auth_mode_is_refused(critical_lines):
    with pytest.raises(SystemExit) as refusal:
        read_sign_in_settings({**ENTRA, "AUTH_MODE": "staging"})

    assert refusal.value.code == 1
    assert critical_lines == ["INVALID AUTH_MODE 'staging': expected 'entra' or 'dev'"]
