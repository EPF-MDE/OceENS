import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.accounts import (
    AccountError, clean_email, create_user, list_users, replace_roles,
)
from oceens.core.auth import read_sign_in_settings
from oceens.models import Program, Role, User
from tests.sign_in_configurations import DEV, ENTRA

EPF = ["epf.fr", "epfedu.fr"]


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
    assert clean_email("  Lea.Martin@EPFEDU.fr ", EPF) == "lea.martin@epfedu.fr"


@pytest.mark.parametrize("raw", [
    "", "lea", "@epf.fr", "a b@epf.fr", "lea@epf", "a@b@epf.fr", "lea@gmail.com", "lea@mail.epf.fr",
])
def test_an_email_that_is_malformed_or_from_another_domain_is_refused(raw):
    with pytest.raises(AccountError) as refusal:
        clean_email(raw, EPF)
    assert refusal.value.reason == "invalid_email"


def accepts(email, domains):
    try:
        return bool(clean_email(email, domains))
    except AccountError:
        return False


@pytest.mark.parametrize("configuration, allowed_domains, entered, signing_in", [
    (DEV, None, EPF, EPF),
    (ENTRA, None, EPF, []),
    (DEV, "", [], EPF),
    (ENTRA, "", [], []),
    (ENTRA, " Example.COM ,", ["example.com"], [" Example.COM "]),
])
def test_an_entered_email_and_a_sign_in_fall_back_to_different_domains(
    configuration, allowed_domains, entered, signing_in
):
    if allowed_domains is not None:
        configuration = {**configuration, "ALLOWED_DOMAINS": allowed_domains}
    settings = read_sign_in_settings(configuration)
    assert [
        domain for domain in ("epf.fr", "epfedu.fr", "example.com")
        if accepts(f"lea@{domain}", settings.account_domains)
    ] == entered
    assert [domain for domain in settings.allowed_domains if domain] == signing_in


def test_users_are_listed_with_their_roles_and_a_name_drawn_from_their_email(session):
    admin, lea = list_users(session)
    assert sorted(admin.pop("roles")) == ["admin", "facilitator:INFO;MECA"]
    assert sorted(admin.pop("split_roles")) == [("admin", []), ("facilitator", ["INFO", "MECA"])]
    assert admin == {
        "user_id": 1, "mail": "jean-luc.petit@epf.fr", "initials": "JLP", "name": "Jean-Luc Petit",
    }
    assert lea == {
        "user_id": 2, "mail": "Lea@epfedu.fr", "initials": "L", "name": "Lea", "roles": ["student"],
        "split_roles": [("student", [])],
    }


def test_a_new_user_is_a_student(session):
    user = create_user(session, " New@EPF.fr ", EPF)
    assert (user.user_id, user.mail) == (3, "new@epf.fr")
    assert saved(session)["new@epf.fr"] == ["student"]


@pytest.mark.parametrize("email, reason", [
    ("lea@gmail.com", "invalid_email"), ("lea@epfedu.fr", "user_exists"),
])
def test_a_user_that_is_refused_is_not_saved(session, email, reason):
    before = saved(session)
    with pytest.raises(AccountError) as refusal:
        create_user(session, email, EPF)
    assert refusal.value.reason == reason
    assert saved(session) == before


def test_a_user_whose_role_cannot_be_saved_is_not_saved_either(session):
    before = saved(session)
    refuse_new_roles(session)
    with pytest.raises(IntegrityError):
        create_user(session, "new@epf.fr", EPF)
    session.commit()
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


def test_roles_that_cannot_be_saved_leave_the_old_ones(session):
    before = saved(session)
    refuse_new_roles(session)
    with pytest.raises(IntegrityError):
        replace_roles(session, 1, ["student"])
    session.commit()
    assert saved(session) == before
