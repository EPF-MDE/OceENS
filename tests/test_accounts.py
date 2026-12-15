"""Les utilisateurs, leurs rôles et la règle du mail : `oceens.accounts`."""

import json
import os
import subprocess
import sys

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.accounts import (
    AccountError, clean_email, create_user, list_users, replace_roles,
)
from oceens.models import Program, Role, User


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            Program(code="MECA", name="Mécanique", campus="Montpellier"),
            User(user_id=1, mail="jean-luc.petit@epf.fr"),
            Role(user_id=1, role="admin"), Role(user_id=1, role="facilitator:INFO;MECA"),
            User(user_id=2, mail="Lea@epfedu.fr"),
        ])
        session.commit()
        yield session


def saved(session):
    """Les comptes et leurs rôles, relus dans une session neuve."""
    with Session(session.get_bind()) as fresh:
        return {
            user.mail: sorted(fresh.exec(select(Role.role).where(Role.user_id == user.user_id)))
            for user in fresh.exec(select(User))
        }


def refuse_new_roles(session):
    session.exec(text(
        "CREATE TRIGGER refuse BEFORE INSERT ON roles BEGIN SELECT RAISE(ABORT, 'refused'); END"
    ))
    session.commit()


def test_an_email_is_trimmed_and_lowercased():
    assert clean_email("  Lea.Martin@EPFEDU.fr ") == "lea.martin@epfedu.fr"


@pytest.mark.parametrize("raw", [
    "", "lea", "@epf.fr", "a b@epf.fr", "lea@epf", "a@b@epf.fr", "lea@gmail.com", "lea@mail.epf.fr",
])
def test_an_email_that_is_malformed_or_from_another_domain_is_refused(raw):
    with pytest.raises(AccountError) as refusal:
        clean_email(raw)
    assert refusal.value.reason == "invalid_email"


DOMAINS_PROBE = """
import json
from oceens.accounts import AccountError, clean_email
from oceens.core.auth import sign_in_settings

def accepted(email):
    try:
        return bool(clean_email(email))
    except AccountError:
        return False

print("RESULT", json.dumps([
    [domain for domain in ("epf.fr", "epfedu.fr", "example.com") if accepted("lea@" + domain)],
    [domain for domain in sign_in_settings.allowed_domains if domain],
]))
"""
EPF = ["epf.fr", "epfedu.fr"]


@pytest.mark.parametrize("mode, allowed_domains, entered, signing_in", [
    ("dev", None, EPF, EPF),
    ("entra", None, EPF, []),
    ("dev", "", [], EPF),
    ("entra", "", [], []),
    ("entra", " Example.COM ,", ["example.com"], [" Example.COM "]),
])
def test_an_entered_email_and_a_sign_in_fall_back_to_different_domains(
    tmp_path, mode, allowed_domains, entered, signing_in
):
    """`ALLOWED_DOMAINS` est lu à l'import : chaque cas tourne dans un processus neuf."""
    env = {name: value for name, value in os.environ.items() if name != "ALLOWED_DOMAINS"}
    env |= {
        "AUTH_MODE": mode, "LOCAL_DATABASE_DIR": str(tmp_path), "PYTHON_DOTENV_DISABLED": "1",
        "ENTRA_CLIENT_ID": "test-client", "ENTRA_CLIENT_SECRET": "test-secret",
        "ENTRA_TENANT_ID": "test-tenant", "SECRET_KEY": "test-key",
    }
    if allowed_domains is not None:
        env["ALLOWED_DOMAINS"] = allowed_domains
    result = subprocess.run(
        [sys.executable, "-c", DOMAINS_PROBE],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    [line] = [line for line in result.stdout.splitlines() if line.startswith("RESULT ")]
    assert json.loads(line.removeprefix("RESULT ")) == [entered, signing_in]


def test_users_are_listed_with_their_roles_and_a_name_drawn_from_their_email(session):
    admin, lea = list_users(session)
    assert sorted(admin.pop("roles")) == ["admin", "facilitator:INFO;MECA"]
    assert admin == {
        "user_id": 1, "mail": "jean-luc.petit@epf.fr", "initials": "JLP", "name": "Jean-Luc Petit",
    }
    assert lea == {
        "user_id": 2, "mail": "Lea@epfedu.fr", "initials": "L", "name": "Lea", "roles": ["student"],
    }


def test_a_new_user_is_a_student(session):
    user = create_user(session, " New@EPF.fr ")
    assert (user.user_id, user.mail) == (3, "new@epf.fr")
    assert saved(session)["new@epf.fr"] == ["student"]


@pytest.mark.parametrize("email, reason", [
    ("lea@gmail.com", "invalid_email"), ("lea@epfedu.fr", "user_exists"),
])
def test_a_user_that_is_refused_is_not_saved(session, email, reason):
    before = saved(session)
    with pytest.raises(AccountError) as refusal:
        create_user(session, email)
    assert refusal.value.reason == reason
    assert saved(session) == before


def test_a_user_whose_role_cannot_be_saved_is_not_saved_either(session):
    before = saved(session)
    refuse_new_roles(session)
    with pytest.raises(IntegrityError):
        create_user(session, "new@epf.fr")
    session.commit()  # rien ne doit rester en attente dans la session de l'appelant
    assert saved(session) == before


def test_new_roles_replace_the_old_ones(session):
    roles = ["campus_manager:Cachan;Montpellier", "program_manager:INFO"]
    assert replace_roles(session, 1, roles).mail == "jean-luc.petit@epf.fr"
    assert saved(session) == {"jean-luc.petit@epf.fr": roles, "Lea@epfedu.fr": []}


@pytest.mark.parametrize("user_id, roles, reason, role", [
    (1, ["student", "king"], "invalid_role", "king"),
    (1, ["campus_manager"], "invalid_role", "campus_manager"),
    (1, ["campus_manager:Cachan;Paris"], "invalid_role", "campus_manager:Cachan;Paris"),
    (99, ["king"], "invalid_role", "king"),
    (99, ["student"], "unknown_user", None),
])
def test_roles_that_are_refused_leave_the_old_ones(session, user_id, roles, reason, role):
    before = saved(session)
    with pytest.raises(AccountError) as refusal:
        replace_roles(session, user_id, roles)
    assert (refusal.value.reason, refusal.value.role) == (reason, role)
    assert saved(session) == before


def test_roles_that_cannot_be_saved_leave_the_session_usable(session):
    refuse_new_roles(session)
    with pytest.raises(IntegrityError):
        replace_roles(session, 1, ["student"])
    session.commit()
    assert saved(session)["jean-luc.petit@epf.fr"] == []
