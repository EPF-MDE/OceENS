"""Qui est connecté, et avec quels rôles : `oceens.core.security.signed_in_user`."""

import pytest
from fastapi import Request
from sqlmodel import Session, SQLModel, create_engine

from oceens.core.security import signed_in_user
from oceens.models import Role, User


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            User(user_id=1, mail="lea@epf.fr"),
            User(user_id=2, mail="both@epf.fr"),
            Role(user_id=2, role="facilitator:GEN"),
            Role(user_id=2, role="program_manager:INFO;MECA"),
        ])
        session.commit()
        yield session


def request_from(user):
    return Request({"type": "http", "session": {"user": user} if user else {}})


def test_nobody_is_signed_in(session):
    assert signed_in_user(request_from(None), session) == (None, [])


@pytest.mark.parametrize("email, roles", [
    ("both@epf.fr", ["facilitator:GEN", "program_manager:INFO;MECA"]),
    ("Both@EPF.fr", ["facilitator:GEN", "program_manager:INFO;MECA"]),
    ("lea@epf.fr", ["student"]),
    ("unknown@epf.fr", ["student"]),
])
def test_the_user_comes_with_every_role_or_as_a_student(session, email, roles):
    user = {"name": "Test", "email": email}
    found, found_roles = signed_in_user(request_from(user), session)
    assert (found, sorted(found_roles)) == (user, roles)
