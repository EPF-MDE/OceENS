import pytest

from oceens.core import auth

ENTRA = ("ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "ENTRA_TENANT_ID")


@pytest.fixture(autouse=True)
def entra(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "entra")
    monkeypatch.setenv("SECRET_KEY", "test-key")
    for name in ENTRA:
        monkeypatch.setenv(name, "x")


def test_the_three_entra_settings_are_enough():
    assert auth._read_sign_in_settings().mode == "entra"


@pytest.mark.parametrize("name", ENTRA)
def test_an_empty_entra_setting_is_refused(monkeypatch, name):
    monkeypatch.setenv(name, "")

    with pytest.raises(SystemExit) as refusal:
        auth._read_sign_in_settings()

    assert refusal.value.code == 1
