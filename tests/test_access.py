import pytest

from tests.seeded_app import PROGRAM_MANAGER, seeded_database, sign_in


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


@pytest.mark.parametrize("email, status, error", [
    (None, 401, "Non authentifié."), (PROGRAM_MANAGER, 403, "Accès refusé."),
])
def test_a_refused_provider_test_is_readable(email, status, error):
    answer = sign_in(email).get("/backend/providers/1/test")

    assert (answer.status_code, answer.json()) == (status, {"ok": False, "error": error})
