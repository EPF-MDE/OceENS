"""Contrôle de rôle des routes qui modifient les rôles, les sondages et les synthèses.

Chaque test passe par la route HTTP, sur une base SQLite jetable.
Le TestClient de Starlette demande le paquet `httpx2`, absent de requirements.txt.
"""

import base64
import json
import os

import itsdangerous
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine

# main.py lit ces variables à l'import et s'arrête si elles manquent.
for name in ("ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "ENTRA_TENANT_ID", "SECRET_KEY"):
    os.environ.setdefault(name, "test")

from core.database import get_session
from main import app
from models import Program, Role, Summary, Survey, User

ADMIN = "admin@epf.fr"
FACILITATOR = "facilitator@epf.fr"
STUDENT = "student@epfedu.fr"
STUDENT_ID = 3
SURVEY_ID = 1

# (méthode, chemin, corps de la requête)
GUARDED_ROUTES = [
    pytest.param(
        "PUT", f"/api/users/{STUDENT_ID}/role", {"json": {"roles": ["facilitator:INFO"]}},
        id="roles",
    ),
    pytest.param(
        "POST", f"/api/surveys/{SURVEY_ID}/status", {"data": {"status": "0"}}, id="status"
    ),
    pytest.param("DELETE", f"/api/surveys/{SURVEY_ID}", {}, id="delete"),
    pytest.param("POST", f"/api/surveys/{SURVEY_ID}/delete", {}, id="delete-form"),
    pytest.param(
        "POST", f"/api/surveys/{SURVEY_ID}/destroy-summaries", {}, id="destroy-summaries"
    ),
]


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Program(code="INFO", name="Informatique", campus="Cachan"))
        session.add(User(user_id=1, mail=ADMIN))
        session.add(User(user_id=2, mail=FACILITATOR))
        session.add(User(user_id=STUDENT_ID, mail=STUDENT))
        session.commit()
        session.add(Role(user_id=1, role="admin"))
        session.add(Role(user_id=2, role="facilitator:INFO"))
        session.add(Role(user_id=STUDENT_ID, role="student"))
        session.add(Survey(survey_id=SURVEY_ID, program="INFO", status=1))
        session.commit()
        session.add(
            Summary(survey_id=SURVEY_ID, summary_text="Synthèse", metadata_text="")
        )
        session.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    def test_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    # https : le cookie de session est marqué « Secure »
    yield TestClient(app, base_url="https://testserver", follow_redirects=False)
    app.dependency_overrides.clear()


def sign_in(client, email):
    """Pose le cookie de session que le login Microsoft aurait créé."""
    data = base64.b64encode(json.dumps({"user": {"email": email}}).encode())
    signer = itsdangerous.TimestampSigner(os.environ["SECRET_KEY"])
    client.cookies.set("session", signer.sign(data).decode())


def dump(engine):
    """Contenu complet de la base, pour vérifier qu'une requête n'y change rien."""
    connection = engine.raw_connection()
    try:
        return list(connection.driver_connection.iterdump())
    finally:
        connection.close()


@pytest.mark.parametrize("email", [None, STUDENT], ids=["signed-out", "student"])
@pytest.mark.parametrize("method, path, body", GUARDED_ROUTES)
def test_refused_without_an_allowed_role(client, engine, method, path, body, email):
    if email:
        sign_in(client, email)
    before = dump(engine)

    response = client.request(method, path, **body)

    assert response.status_code == 403
    # Le refus vient du contrôle de rôle, pas du contrôle de formation qui le suit.
    assert response.json()["error"].startswith("Accès refusé.")
    assert dump(engine) == before


def test_admin_changes_roles(client, engine):
    sign_in(client, ADMIN)

    response = client.put(
        f"/api/users/{STUDENT_ID}/role", json={"roles": ["facilitator:INFO"]}
    )

    assert response.status_code == 200
    with Session(engine) as session:
        assert session.get(Role, (STUDENT_ID, "facilitator:INFO"))
        assert session.get(Role, (STUDENT_ID, "student")) is None


def test_facilitator_closes_a_survey_of_their_program(client, engine):
    sign_in(client, FACILITATOR)

    response = client.post(f"/api/surveys/{SURVEY_ID}/status", data={"status": "0"})

    assert response.status_code == 303
    with Session(engine) as session:
        assert session.get(Survey, SURVEY_ID).status == 0
