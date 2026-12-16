import logging
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.routing import iter_route_contexts
from requests.exceptions import ConnectionError as Unreachable
from sqlalchemy import text
from sqlmodel import Session, SQLModel
from starlette.routing import compile_path

import oceens.llm
import oceens.services.export_pdf
from oceens.core.database import engine
from oceens.main import app
from oceens.models import (
    Answer, LLMProvider, Option, Prompt, Question, Respondent, Section, Template, User,
)
from tests.seeded_app import (
    ADMIN, CAMPUS_MANAGER, CLOSED, DRAFT, FACILITATOR, GENERATING, LEA, OPEN, PROGRAM_MANAGER, TOM,
    plain, requested, seeded_database, sign_in,
)


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


def add(*rows):
    with Session(engine) as session:
        session.add_all(rows)
        session.commit()


def refuse(operation, table):
    with engine.begin() as connection:
        connection.execute(text(
            f"CREATE TRIGGER refusal BEFORE {operation} ON {table} BEGIN SELECT RAISE(ABORT, 'refused'); END"
        ))


def read_rows():
    with Session(engine) as session:
        return {
            (table.name, *(row[column.name] for column in table.primary_key)): dict(row)
            for table in SQLModel.metadata.sorted_tables
            for row in session.connection().execute(table.select()).mappings()
        }


class Changes:
    def __init__(self):
        self.before = read_rows()

    def read(self):
        after = read_rows()
        added = {key: {name: value for name, value in row.items() if value is not None}
                 for key, row in after.items() if key not in self.before}
        edited = {key: {name: value for name, value in row.items() if value != self.before[key][name]}
                  for key, row in after.items() if key in self.before and row != self.before[key]}
        return added, edited, set(self.before) - set(after)


NOTHING = ({}, {}, set())


def refusal(answer):
    if answer.is_redirect:
        return answer.status_code, answer.headers["location"]
    assert list(answer.json()) == ["error"]
    return answer.status_code, answer.json()["error"]


def replace_everywhere(monkeypatch, original, fake):
    for name, module in list(sys.modules.items()):
        if name.split(".")[0] == "oceens":
            for attribute, value in list(vars(module).items()):
                if value is original:
                    monkeypatch.setattr(module, attribute, fake)


def new_survey(**fields):
    return {
        "template_id": 1, "campus": "Cachan", "program": "INFO", "semester": "S1",
        "school_year": "2026-2027", "draft": 0, "ues": [], "students": [],
    } | fields


def test_replacing_a_draft_survey():
    changes = Changes()
    answer = sign_in(ADMIN).post("/api/surveys", json=new_survey(
        program="GEN", school_year="2025-2026", draft=1,
        ues=[{"id": 1, "name": "Maths", "modules": [
            {"id": 1, "name": "Algèbre", "teachers": ["anna dupont", "ZOÉ ROY"], "one_teacher_in_list": True},
            {"id": 2, "name": "Analyse", "teachers": []},
        ]}],
        students=[TOM, "new@epfedu.fr", "new@epfedu.fr"],
    ))
    assert (answer.status_code, answer.json()) == (200, {
        "message": "Survey créé avec succès", "survey_id": 7, "nb_emails_lus": 3,
        "nb_users_crees": 1, "nb_users_existants": 2, "nb_repondre_inseres": 2,
    })
    assert changes.read() == ({
        ("surveys", 7): {"survey_id": 7, "template_id": 1, "program": "GEN", "semester": "S1",
                         "school_year": "2025-2026", "status": DRAFT},
        ("modules", 6): {"module_id": 6, "survey_id": 7, "name": "Algèbre", "ue": "Maths",
                         "teacher": "Anna Dupont, Zoé Roy", "one_teacher_in_list": True},
        ("modules", 7): {"module_id": 7, "survey_id": 7, "name": "Analyse", "ue": "Maths",
                         "one_teacher_in_list": False},
        ("users", 8): {"user_id": 8, "mail": "new@epfedu.fr"},
        ("respondents", 7, 6): {"survey_id": 7, "user_id": 6},
        ("respondents", 7, 8): {"survey_id": 7, "user_id": 8},
    }, {}, {("surveys", 3), ("modules", 5), ("respondents", 3, 5)})


def test_creating_a_survey_without_students():
    changes = Changes()
    answer = sign_in(PROGRAM_MANAGER).post("/api/surveys", json=new_survey())
    assert (answer.status_code, answer.json()) == (200, {"message": "Survey créé avec succès", "survey_id": 7})
    assert changes.read() == ({("surveys", 7): {
        "survey_id": 7, "template_id": 1, "program": "INFO", "semester": "S1",
        "school_year": "2026-2027", "status": CLOSED,
    }}, {}, set())


@pytest.mark.parametrize("fields, error", [
    ({"program": "GEN"}, "Formation 'GEN' non autorisée pour votre rôle."),
    ({"school_year": "2024-2025"}, "Un sondage existe déjà pour la même formation, même semestre, même année !"),
])
def test_a_survey_that_cannot_be_created(fields, error):
    changes = Changes()
    answer = sign_in(PROGRAM_MANAGER).post("/api/surveys", json=new_survey(**fields))
    assert (answer.status_code, answer.json()) == (403, {"error": error})
    assert changes.read() == NOTHING


def test_a_draft_stays_when_its_replacement_fails():
    changes = Changes()
    refuse("INSERT", "respondents")
    answer = sign_in(ADMIN).post("/api/surveys", json=new_survey(
        program="GEN", school_year="2025-2026", students=["new@epfedu.fr"],
    ))
    assert answer.status_code == 500
    assert answer.json()["error"].startswith("Erreur lors de la création du survey : ")
    assert changes.read() == NOTHING


ANSWERS = [
    {"section_id": 1, "question_id": 1, "value": "9"},
    {"section_id": 2, "question_id": 2, "value": "ignored", "option_id": 2, "module_id": 2, "teacher": "Zoé Roy"},
]


def test_answering_a_survey():
    changes = Changes()
    answer = sign_in(LEA).post("/api/surveys/2", json={"answers": ANSWERS})
    assert (answer.status_code, answer.json()) == (200, {"message": "Réponses enregistrées avec succès"})
    added, edited, removed = changes.read()
    sent = added[("submissions", 5)].pop("created_at")
    assert sent.startswith(str(date.today().year))
    assert edited[("respondents", 2, 5)].pop("submission_date")[:10] == sent[:10]
    assert (added, edited, removed) == ({
        ("submissions", 5): {"submission_id": 5, "survey_id": 2},
        ("answers", 8): {"answer_id": 8, "submission_id": 5, "question_id": 1, "value": "9"},
        ("answers", 9): {"answer_id": 9, "submission_id": 5, "question_id": 2, "option_id": 2,
                         "module_id": 2, "teacher": "Zoé Roy", "value": "Non"},
    }, {("respondents", 2, 5): {}}, set())


@pytest.mark.parametrize("email, survey_id, answers, status, error", [
    (LEA, 99, [], 409, "Survey introuvable."),
    (TOM, 1, [], 403, "Le sondage est fermé"),
    (TOM, 2, [], 403, "Vous n'êtes pas autorisé ou assigné à répondre à ce sondage."),
    (TOM, 4, [], 409, "Vous avez déjà soumis vos réponses pour ce sondage."),
    (LEA, 2, [{"section_id": 1, "question_id": 98, "value": ""}, {"section_id": 1, "question_id": 97, "value": ""}],
     422, "Question(s) hors du questionnaire : 97, 98"),
    (LEA, 2, [{"section_id": 2, "question_id": 2, "option_id": 3, "value": ""}],
     422, "Option 3 invalide pour la question 2."),
    (LEA, 2, [{"section_id": 2, "question_id": 2, "option_id": 99, "value": ""}],
     422, "Option 99 invalide pour la question 2."),
])
def test_answers_that_are_refused(email, survey_id, answers, status, error):
    changes = Changes()
    answer = sign_in(email).post(f"/api/surveys/{survey_id}", json={"answers": answers})
    assert (answer.status_code, answer.json()) == (status, {"error": error})
    assert changes.read() == NOTHING


def test_answers_are_saved_whole_or_not_at_all():
    changes = Changes()
    refuse("UPDATE", "respondents")
    answer = sign_in(LEA).post("/api/surveys/2", json={"answers": ANSWERS})
    assert answer.status_code == 500
    assert answer.json()["error"].startswith("Erreur lors de l'enregistrement : ")
    assert changes.read() == NOTHING


def test_a_facilitator_opens_then_closes_a_survey():
    client = sign_in(FACILITATOR)
    changes = Changes()
    back = {"referer": "http://oceens.test/dashboard/facilitator?semester=S1"}
    for status in (OPEN, CLOSED):
        answer = client.post("/api/surveys/3/status", data={"status": status}, headers=back)
        assert (answer.status_code, answer.headers["location"]) == (303, "http://oceens.test/dashboard/facilitator")
        assert changes.read() == ({}, {("surveys", 3): {"status": status}}, set())


@pytest.mark.parametrize("survey_id, status, code, error", [
    (1, GENERATING, 400, "Statut invalide."),
    (99, OPEN, 409, "Sondage introuvable."),
    (3, OPEN, 403, "Formation non autorisée pour votre rôle."),
])
def test_a_status_that_is_refused(survey_id, status, code, error):
    changes = Changes()
    answer = sign_in(PROGRAM_MANAGER).post(f"/api/surveys/{survey_id}/status", data={"status": status})
    assert (answer.status_code, answer.json()) == (code, {"error": error})
    assert changes.read() == NOTHING


SURVEY_1 = {
    ("surveys", 1), ("respondents", 1, 5), ("respondents", 1, 6), ("submissions", 1), ("submissions", 4),
    ("modules", 1), ("modules", 2), ("summaries", 1), ("summaries", 2), ("summaries", 3),
    ("answers", 1), ("answers", 2), ("answers", 3), ("answers", 4), ("answers", 5),
}


def test_deleting_a_survey_removes_its_rows_and_the_students_left_without_one():
    add(User(user_id=8, mail="only@epfedu.fr"), Respondent(survey_id=1, user_id=8))
    changes = Changes()
    answer = sign_in(ADMIN).delete("/api/surveys/1")
    assert (answer.status_code, answer.json()) == (200, {"message": "Sondage supprimé avec succès."})
    assert changes.read() == ({}, {}, SURVEY_1 | {("users", 8), ("respondents", 1, 8)})


@pytest.mark.parametrize("email, dashboard", [
    (ADMIN, "/dashboard/admin"), (PROGRAM_MANAGER, "/dashboard/program-manager"),
])
def test_deleting_a_survey_from_a_form_leads_to_the_dashboard(email, dashboard):
    changes = Changes()
    answer = sign_in(email).post("/api/surveys/1/delete")
    assert (answer.status_code, answer.headers["location"]) == (303, dashboard)
    assert changes.read() == ({}, {}, SURVEY_1)


@pytest.mark.parametrize("survey_id, status, error", [
    (99, 409, "Sondage introuvable."), (3, 403, "Formation non autorisée pour votre rôle."),
])
def test_a_deletion_that_is_refused(survey_id, status, error):
    changes = Changes()
    answer = sign_in(PROGRAM_MANAGER).delete(f"/api/surveys/{survey_id}")
    assert (answer.status_code, answer.json()) == (status, {"error": error})
    assert changes.read() == NOTHING


def test_a_deletion_that_fails_keeps_every_row_and_says_so(caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("uvicorn"), "propagate", True)
    changes = Changes()
    refuse("DELETE", "surveys")
    answer = sign_in(ADMIN).delete("/api/surveys/1")
    assert (answer.status_code, answer.json()) == (500, {"error": "Le sondage n'a pas pu être supprimé."})
    assert changes.read() == NOTHING
    [record] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert record.getMessage() == "Suppression du sondage 1 annulée"
    assert "SQL parameters hidden" in caplog.text


@pytest.mark.parametrize("email, dashboard", [
    (ADMIN, "/dashboard/admin"), (PROGRAM_MANAGER, "/dashboard/program-manager"),
])
def test_a_deletion_that_fails_from_a_form_shows_an_error_page(email, dashboard):
    changes = Changes()
    refuse("DELETE", "surveys")
    answer = sign_in(email).post("/api/surveys/1/delete")
    assert answer.status_code == 500
    assert answer.headers["content-type"] == "text/html; charset=utf-8"
    assert "Le sondage n'a pas pu être supprimé." in answer.text
    assert f'href="{dashboard}"' in answer.text
    assert changes.read() == NOTHING


def test_the_csv_export():
    answer = sign_in(CAMPUS_MANAGER).get("/api/surveys/1/export")
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "text/csv; charset=utf-8"
    assert answer.headers["content-disposition"] == "attachment; filename=export_Cachan_INFO_S1_2024-2025.csv"
    survey, section = "Cachan;INFO;2024-2025;S1", "Module / Enseignant;Module / Enseignant"
    satisfied = f"{section};QCU_Satisfaction;2;Satisfait ?;Satisfied?"
    assert answer.content.decode("utf-8").splitlines() == [
        "﻿campus;program;school_year;semester;ue;module;teacher;section;category;question_type;question_id;"
        "question_text_fr;question_text_en;option_id;option_text_fr;option_text_en;is_positive;submission_id;"
        "answer_value",
        f"{survey};;Web;Zoé Roy;{satisfied};1;Oui;Yes;True;1;Oui",
        f"{survey};;Web;Zoé Roy;{section};QCU_Attendance;3;Présent ?;Present?;3;Toujours;Always;;1;Toujours",
        f"{survey};Maths;Algo;éric blanc;{satisfied};1;Oui;Yes;True;1;Oui",
        f"{survey};Maths;Algo;éric blanc;{satisfied};2;Non;No;False;4;Non",
        f"{survey};Maths;Algo;éric blanc, Zoé Roy;{satisfied};1;Oui;Yes;True;1;Oui",
    ]


PDF = b"%PDF-fake" * 500_000


@pytest.fixture
def printed(monkeypatch, tmp_path):
    calls = []

    async def fake(url, survey_id, cookies=None):
        calls.append((url, survey_id, cookies))
        pdf = tmp_path / "survey.pdf"
        pdf.write_bytes(PDF)
        return str(pdf)

    replace_everywhere(monkeypatch, oceens.services.export_pdf.export_survey_to_pdf_service, fake)
    return calls


@pytest.mark.parametrize("query, page_query, filename", [
    ("", "", "survey_4_short_export.pdf"),
    ("?expanded=true", "?expanded=true", "survey_4_full_export.pdf"),
])
def test_the_pdf_export_prints_the_visualisation_page(printed, query, page_query, filename):
    client = sign_in(FACILITATOR)
    session_cookie = client.cookies["session"]
    answer = client.get(f"/api/surveys/4/export-pdf{query}")
    assert (answer.status_code, answer.content) == (200, PDF)
    assert answer.headers["content-type"] == "application/pdf"
    assert answer.headers["content-disposition"] == f'attachment; filename="{filename}"'
    host = answer.url.split("/")[2]
    assert printed == [(f"http://{host}/api/surveys/4/visualisation{page_query}", 4, [
        {"name": "session", "value": session_cookie, "domain": host, "path": "/"},
    ])]


def test_the_exported_pdf_is_gone_once_sent(printed, tmp_path):
    answer = sign_in(FACILITATOR).get("/api/surveys/4/export-pdf")
    assert (answer.status_code, answer.content) == (200, PDF)
    deadline = time.monotonic() + 5
    while (tmp_path / "survey.pdf").exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not (tmp_path / "survey.pdf").exists()


def test_a_pdf_that_cannot_be_printed(monkeypatch):
    async def fake(url, survey_id, cookies=None):
        return None

    replace_everywhere(monkeypatch, oceens.services.export_pdf.export_survey_to_pdf_service, fake)
    answer = sign_in(ADMIN).get("/api/surveys/4/export-pdf")
    assert (answer.status_code, answer.json()) == (500, {"error": "Failed to generate PDF"})


@pytest.mark.parametrize("survey_id, status, error", [
    (99, 409, "Survey introuvable."), (3, 403, "Formation 'GEN' non autorisée pour votre rôle."),
])
def test_results_that_are_refused(printed, survey_id, status, error):
    client = sign_in(PROGRAM_MANAGER)
    for export in ("export", "export-pdf"):
        answer = client.get(f"/api/surveys/{survey_id}/{export}")
        assert (answer.status_code, answer.json()) == (status, {"error": error})
    answer = client.get(f"/api/surveys/{survey_id}/visualisation")
    assert (answer.status_code, answer.text) == (status, f"<h1>Erreur</h1><p>{error}</p>")
    assert printed == []


@pytest.mark.parametrize("query, referer, expanded, back", [
    ("", None, False, "/"), ("?expanded=true", "http://oceens.test/dashboard/admin", True,
                             "http://oceens.test/dashboard/admin"),
])
def test_the_visualisation_page(query, referer, expanded, back):
    answer = sign_in(ADMIN).get(f"/api/surveys/5/visualisation{query}", headers={"referer": referer})
    assert (answer.status_code, answer.template.name) == (200, "dashboard/visualisation.html")
    context = plain({key: value for key, value in answer.context.items() if key != "request"})
    question = {
        "text": '<text class="text_fr">Satisfait ?</text> <text class="text_en">Satisfied?</text>',
        "question_type": "QCU_Satisfaction", "question_submissions_count": 1,
        "is_positive": ["Oui"], "histo": {"Oui": 1, "Non": 0},
    }
    assert context == {
        "survey": {"survey_id": 5, "template_id": 1, "program": "OLD", "campus": "", "semester": "S1",
                   "school_year": "2023-2024", "status": CLOSED},
        "program": {"code": "OLD", "name": "OLD", "campus": ""},
        "respondents_count": 1, "answers_count": 1, "submissions_count": 1,
        "sections": {"Module / Enseignant": {"section_type": "ME", "modules": {"Chimie": {
            "ue": "Sciences", "teachers": {"Anna Dupont": {
                "questions": {2: question}, "satisfaction_count": 1, "satisfaction_responses_count": 1,
            }},
        }}}},
        "recommendation": {"score": None, "count": 0, "promoters": 0, "passives": 0, "detractors": 0},
        "user": {"name": "Test", "email": ADMIN}, "expanded": expanded, "back_url": back,
    }


def test_the_cost_of_a_survey():
    client = sign_in(ADMIN)
    answer = client.get("/api/surveys/1/cost")
    assert (answer.status_code, answer.json()) == (200, {
        "ok": True, "cost_label": "2,25 € à 2,50 €", "cost_min": 2.25, "cost_max": 2.5,
        "input_tokens": 1_000_000, "output_tokens": 500_000,
        "summaries_total": 1, "summaries_priced": 1, "summaries_unpriced": 0, "models": ["small"],
    })
    assert refusal(client.get("/api/surveys/99/cost")) == (303, "/")


def students(survey_id, *rows):
    return {"survey_id": survey_id, "count": len(rows),
            "students": [{"mail": mail, "has_answered": answered} for mail, answered in rows]}


def test_the_students_of_a_survey():
    client = sign_in(PROGRAM_MANAGER)
    assert client.get("/api/surveys/1/students").json() == students(1, (LEA, True), (TOM, False))

    changes = Changes()
    answer = client.post("/api/surveys/2/students", json={
        "emails": [" Lea.Martin@epfedu.fr", TOM, "new@epf.fr", "NEW@epf.fr", " "],
    })
    assert (answer.status_code, answer.json()) == (200, students(
        2, (LEA, False), ("new@epf.fr", False), (TOM, False),
    ) | {"message": "Liste des étudiants mise à jour.", "added_count": 2,
         "already_assigned_count": 1, "created_users_count": 1})
    assert changes.read() == ({
        ("users", 8): {"user_id": 8, "mail": "new@epf.fr"},
        ("respondents", 2, 6): {"survey_id": 2, "user_id": 6},
        ("respondents", 2, 8): {"survey_id": 2, "user_id": 8},
    }, {}, set())

    changes = Changes()
    answer = client.delete("/api/surveys/2/students", params={"email": " TOM.petit@epfedu.fr "})
    assert (answer.status_code, answer.json()) == (200, students(
        2, (LEA, False), ("new@epf.fr", False),
    ) | {"message": "Étudiant retiré du sondage."})
    assert changes.read() == ({}, {}, {("respondents", 2, 6)})


@pytest.mark.parametrize("method, survey_id, sent, status, error", [
    ("GET", 99, {}, 303, "/"),
    ("GET", 3, {}, 403, "Formation non autorisée pour votre rôle."),
    ("POST", 99, {"json": {"emails": [TOM]}}, 303, "/"),
    ("POST", 3, {"json": {"emails": [TOM]}}, 403, "Formation non autorisée pour votre rôle."),
    ("POST", 2, {"json": {"emails": [TOM, "x@gmail.com", "bad"]}}, 422,
     "Adresse(s) e-mail invalide(s) ou domaine non autorisé : x@gmail.com, bad"),
    ("POST", 2, {"json": {"emails": [" "]}}, 400, "Saisissez au moins une adresse e-mail."),
    ("DELETE", 99, {"params": {"email": TOM}}, 303, "/"),
    ("DELETE", 3, {"params": {"email": LEA}}, 403, "Formation non autorisée pour votre rôle."),
    ("DELETE", 2, {"params": {"email": TOM}}, 409, "Étudiant non associé à ce sondage."),
    ("DELETE", 1, {"params": {"email": LEA}}, 409, "Cet étudiant a déjà répondu et ne peut plus être retiré."),
])
def test_students_that_are_refused(method, survey_id, sent, status, error):
    changes = Changes()
    answer = sign_in(PROGRAM_MANAGER).request(method, f"/api/surveys/{survey_id}/students", **sent)
    assert refusal(answer) == (status, error)
    assert changes.read() == NOTHING


@pytest.fixture
def inactive_template():
    add(
        Template(template_id=3, name="Essai", user_id=1, active=False),
        Section(section_id=3, template_id=3, name="Libre", order=2, section_type="F"),
        Section(section_id=4, template_id=3, name="Répondue", order=1),
        Question(question_id=4, section_id=3, question_type="QCU", language="fr", text_fr="Q4", is_optional=True),
        Question(question_id=5, section_id=4, question_type="Question_ouverte", text_fr="Q5"),
        Option(option_id=4, question_id=4, text_fr="Oui", text_en="Yes", is_positive=1),
        Answer(answer_id=8, submission_id=1, question_id=5, module_id=1, teacher="Zoé Roy", value="Bien"),
        Answer(answer_id=9, submission_id=4, question_id=5, module_id=1, teacher="Zoé Roy", value="Mal"),
    )


def test_generating_then_destroying_summaries(inactive_template):
    client = sign_in(PROGRAM_MANAGER)
    changes = Changes()
    answer = client.post("/api/surveys/1/generate-summaries", json={"prompt_id": 2})
    assert (answer.status_code, answer.json()) == (200, {"message": "everything's fine !"})
    assert changes.read() == ({("summaries", 5): {
        "summary_id": 5, "survey_id": 1, "module_id": 1, "teacher": "Zoé Roy", "question_id": 5,
        "prompt_id": 2, "http_status": 0,
    }}, {("surveys", 1): {"status": GENERATING}}, set())
    answer = client.post("/api/surveys/1/destroy-summaries", headers={"referer": "http://oceens.test/x?y=1"})
    assert (answer.status_code, answer.headers["location"]) == (303, "http://oceens.test/x")
    assert changes.read() == ({}, {}, {("summaries", 1), ("summaries", 2), ("summaries", 3)})


@pytest.mark.parametrize("email, action, survey_id, status, error", [
    (ADMIN, "generate", 99, 409, "Survey introuvable."),
    (PROGRAM_MANAGER, "generate", 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
    (FACILITATOR, "generate", 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
    (ADMIN, "generate", 4, 409, "Le sondage est déjà en cours de génération."),
    (ADMIN, "generate", 2, 409, "Le sondage n'est pas fermé."),
    (ADMIN, "generate", 1, 409, "Aucune réponse dans ce sondage"),
    (ADMIN, "destroy", 99, 409, "Survey introuvable."),
    (PROGRAM_MANAGER, "destroy", 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
])
def test_summaries_that_are_refused(email, action, survey_id, status, error):
    changes = Changes()
    answer = sign_in(email).post(f"/api/surveys/{survey_id}/{action}-summaries", json={"prompt_id": 1})
    assert (answer.status_code, answer.json()) == (status, {"error": error})
    assert changes.read() == NOTHING


def test_creating_a_user():
    changes = Changes()
    answer = sign_in(ADMIN).post("/api/users", json={"email": " New@EPF.fr "})
    assert (answer.status_code, answer.json()) == (200, {"user_id": 8, "mail": "new@epf.fr", "roles": ["student"]})
    assert changes.read() == ({
        ("users", 8): {"user_id": 8, "mail": "new@epf.fr"},
        ("roles", 8, "student"): {"user_id": 8, "name": "student"},
    }, {}, set())


def test_replacing_the_roles_of_a_user():
    changes = Changes()
    roles = ["facilitator:INFO", "campus_manager:Cachan;Montpellier"]
    answer = sign_in(ADMIN).put("/api/users/7/role", json={"roles": roles})
    assert (answer.status_code, answer.json()) == (200, {"user_id": 7, "mail": "both@epf.fr", "roles": roles})
    assert changes.read() == (
        {("roles", 7, role): {"user_id": 7, "name": role} for role in roles}, {},
        {("roles", 7, "facilitator:GEN"), ("roles", 7, "program_manager:MECA")},
    )


@pytest.mark.parametrize("method, path, body, status, answered", [
    ("POST", "", {"email": "x@gmail.com"}, 422, {"error": "Adresse e-mail invalide ou domaine non autorisé."}),
    ("POST", "", {"email": "a b@epf.fr"}, 422, {"error": "Adresse e-mail invalide ou domaine non autorisé."}),
    ("POST", "", {"email": LEA.upper()}, 409, {"error": "Cet utilisateur existe déjà."}),
    ("PUT", "/6/role", {"roles": ["student", "king"]}, 422, {"detail": "Rôle invalide : 'king'"}),
    ("PUT", "/6/role", {"roles": ["campus_manager:Paris"]}, 422,
     {"detail": "Rôle invalide : 'campus_manager:Paris'"}),
    ("PUT", "/6/role", {"roles": ["campus_manager"]}, 422, {"detail": "Rôle invalide : 'campus_manager'"}),
    ("PUT", "/99/role", {"roles": ["student"]}, 409, {"detail": "Utilisateur 99 introuvable"}),
])
def test_users_that_are_refused(method, path, body, status, answered):
    changes = Changes()
    answer = sign_in(ADMIN).request(method, f"/api/users{path}", json=body)
    assert (answer.status_code, answer.json()) == (status, answered)
    assert changes.read() == NOTHING


def test_roles_that_cannot_be_saved_leave_the_old_ones():
    changes = Changes()
    refuse("INSERT", "roles")
    assert sign_in(ADMIN).put("/api/users/6/role", json={"roles": ["student"]}).status_code == 500
    assert changes.read() == NOTHING


SECTION = {"name": "Neuve", "order": "3", "section_type": "ME"}
QUESTION = {"question_type": "NPS", "language": "en", "text_fr": "Neuve ?", "text_en": "New?", "is_optional": "1"}


@pytest.mark.parametrize("method, path, data, answered, changed", [
    ("POST", "templates", {"name": "Neuf"}, {"template_id": 4},
     ({("templates", 4): {"template_id": 4, "name": "Neuf", "active": False}}, {}, set())),
    ("PUT", "templates/3", {"name": ""}, {}, ({}, {("templates", 3): {"name": None}}, set())),
    ("DELETE", "templates/3", {}, {}, ({}, {}, {
        ("templates", 3), ("sections", 3), ("sections", 4), ("questions", 4), ("questions", 5)})),
    ("POST", "templates/3/toggle-active", {}, {"active": True},
     ({}, {("templates", 3): {"active": True}}, set())),
    ("POST", "templates/3/duplicate", {}, {"template_id": 4}, ({
        ("templates", 4): {"template_id": 4, "name": "Essai (copie)", "active": False},
        ("sections", 5): {"section_id": 5, "template_id": 4, "name": "Répondue", "order": 1},
        ("sections", 6): {"section_id": 6, "template_id": 4, "name": "Libre", "order": 2, "section_type": "F"},
        ("questions", 6): {"question_id": 6, "section_id": 5, "question_type": "Question_ouverte",
                           "text_fr": "Q5", "is_optional": False},
        ("questions", 7): {"question_id": 7, "section_id": 6, "question_type": "QCU", "language": "fr",
                           "text_fr": "Q4", "is_optional": True},
        ("options", 5): {"option_id": 5, "question_id": 7, "text_fr": "Oui", "text_en": "Yes", "is_positive": 1},
    }, {}, set())),
    ("POST", "sections", SECTION | {"template_id": 3}, {"section_id": 5},
     ({("sections", 5): {"section_id": 5, "template_id": 3, "name": "Neuve", "order": 3, "section_type": "ME"}},
      {}, set())),
    ("PUT", "sections/3", SECTION, {},
     ({}, {("sections", 3): {"name": "Neuve", "order": 3, "section_type": "ME"}}, set())),
    ("DELETE", "sections/3", {}, {}, ({}, {}, {("sections", 3), ("questions", 4), ("options", 4)})),
    ("POST", "questions", QUESTION | {"section_id": 3}, {"question_id": 6},
     ({("questions", 6): QUESTION | {"question_id": 6, "section_id": 3, "is_optional": True}}, {}, set())),
    ("PUT", "questions/4", QUESTION | {"is_optional": "0"}, {},
     ({}, {("questions", 4): QUESTION | {"is_optional": False}}, set())),
    ("DELETE", "questions/4", {}, {}, ({}, {}, {("questions", 4), ("options", 4)})),
])
def test_editing_a_template(inactive_template, method, path, data, answered, changed):
    changes = Changes()
    answer = sign_in(ADMIN).request(method, f"/api/{path}", data=data)
    assert (answer.status_code, answer.json()) == (200, {"ok": True} | answered)
    assert changes.read() == changed


ACTIVE = "Désactivez le template avant de le modifier."
USED = "Ce template est utilisé par des sondages existants et ne peut pas être supprimé."
ANSWERED = "Cette question a des réponses existantes et ne peut pas être "


@pytest.mark.parametrize("method, path, data, status, error", [
    ("PUT", "templates/99", {}, 303, "/"),
    ("PUT", "templates/1", {}, 409, ACTIVE),
    ("DELETE", "templates/99", {}, 303, "/"),
    ("DELETE", "templates/1", {}, 409, USED),
    ("POST", "templates/99/toggle-active", {}, 303, "/"),
    ("POST", "templates/99/duplicate", {}, 303, "/"),
    ("POST", "sections", {"template_id": 99}, 303, "/"),
    ("POST", "sections", {"template_id": 1}, 409, ACTIVE),
    ("PUT", "sections/99", {}, 303, "/"),
    ("PUT", "sections/1", {}, 409, ACTIVE),
    ("DELETE", "sections/99", {}, 303, "/"),
    ("DELETE", "sections/1", {}, 409, ACTIVE),
    ("DELETE", "sections/4", {}, 409, "Cette section contient des questions ayant des réponses existantes."),
    ("POST", "questions", {"section_id": 99}, 303, "/"),
    ("POST", "questions", {"section_id": 1}, 409, ACTIVE),
    ("PUT", "questions/99", {}, 303, "/"),
    ("PUT", "questions/2", {}, 409, ACTIVE),
    ("PUT", "questions/5", {}, 409, ANSWERED + "modifiée."),
    ("DELETE", "questions/99", {}, 303, "/"),
    ("DELETE", "questions/2", {}, 409, ACTIVE),
    ("DELETE", "questions/5", {}, 409, ANSWERED + "supprimée."),
])
def test_template_edits_that_are_refused(inactive_template, method, path, data, status, error):
    changes = Changes()
    answer = sign_in(ADMIN).request(method, f"/api/{path}", data=data)
    assert refusal(answer) == (status, error)
    assert changes.read() == NOTHING


@pytest.mark.parametrize("operation, table, method, path, sent, error", [
    ("INSERT", "respondents", "POST", "surveys/2/students", {"json": {"emails": ["new@epf.fr"]}},
     "Impossible d'ajouter les étudiants au sondage."),
    ("DELETE", "respondents", "DELETE", "surveys/2/students", {"params": {"email": LEA}},
     "Impossible de retirer cet étudiant du sondage. ({e})"),
    ("INSERT", "roles", "POST", "users", {"json": {"email": "new@epf.fr"}}, "Impossible de créer cet utilisateur."),
    ("INSERT", "templates", "POST", "templates", {}, "Erreur lors de la création."),
    ("UPDATE", "templates", "PUT", "templates/3", {}, "Erreur lors de la mise à jour."),
    ("DELETE", "templates", "DELETE", "templates/3", {}, "Erreur lors de la suppression."),
    ("UPDATE", "templates", "POST", "templates/3/toggle-active", {}, "Erreur lors de la mise à jour."),
    ("INSERT", "options", "POST", "templates/3/duplicate", {}, "Erreur lors de la duplication."),
    ("INSERT", "sections", "POST", "sections", {"data": {"template_id": 3}}, "Erreur lors de la création."),
    ("UPDATE", "sections", "PUT", "sections/3", {}, "Erreur lors de la mise à jour."),
    ("DELETE", "sections", "DELETE", "sections/3", {}, "Erreur lors de la suppression."),
    ("INSERT", "questions", "POST", "questions", {"data": {"section_id": 3}}, "Erreur lors de la création."),
    ("UPDATE", "questions", "PUT", "questions/4", {}, "Erreur lors de la mise à jour."),
    ("DELETE", "questions", "DELETE", "questions/4", {}, "Erreur lors de la suppression."),
    ("DELETE", "prompts", "DELETE", "prompts/2", {}, "Erreur lors de la suppression."),
])
def test_a_write_that_fails_changes_nothing(inactive_template, operation, table, method, path, sent, error):
    changes = Changes()
    refuse(operation, table)
    answer = sign_in(ADMIN).request(method, f"/api/{path}", **sent)
    assert (answer.status_code, answer.json()) == (500, {"error": error})
    assert changes.read() == NOTHING


PROMPT = {"description": "Neuf", "model": "", "prompt_text": "{ANSWERS} !", "provider_id": "2"}
PROMPT_IN_USE = "Ce+prompt+est+utilisé+par+des+synthèses+existantes+et+ne+peut+pas+être+modifié."


@pytest.mark.parametrize("method, path, status, target, changed", [
    ("POST", "", 303, "?success=Prompt+créé.", ({("prompts", 3): {
        "prompt_id": 3, "description": "Neuf", "prompt_text": "{ANSWERS} !", "provider_id": 2}}, {}, set())),
    ("PUT", "/2", 303, "?success=Prompt+modifié.", ({}, {("prompts", 2): {
        "description": "Neuf", "model": None, "prompt_text": "{ANSWERS} !", "provider_id": 2}}, set())),
    ("PUT", "/99", 303, "?error=Prompt+introuvable.", NOTHING),
    ("PUT", "/1", 409, f"?error={PROMPT_IN_USE}", NOTHING),
])
def test_saving_a_prompt(method, path, status, target, changed):
    changes = Changes()
    answer = sign_in(ADMIN).request(method, f"/api/prompts{path}", data=PROMPT)
    assert (answer.status_code, unquote(answer.headers["location"])) == (status, f"/backend/prompts{target}")
    assert changes.read() == changed


@pytest.mark.parametrize("operation, method, path, target", [
    ("INSERT", "POST", "", "/new?error=Erreur+lors+de+la+création."),
    ("UPDATE", "PUT", "/2", "/2/edit?error=Erreur+lors+de+la+mise+à+jour."),
])
def test_a_prompt_that_cannot_be_saved(operation, method, path, target):
    changes = Changes()
    refuse(operation, "prompts")
    answer = sign_in(ADMIN).request(method, f"/api/prompts{path}", data=PROMPT)
    assert (answer.status_code, unquote(answer.headers["location"])) == (303, f"/backend/prompts{target}")
    assert changes.read() == NOTHING


@pytest.mark.parametrize("prompt_id, status, answered, removed", [
    (2, 200, {"ok": True}, {("prompts", 2)}),
    (1, 409, {"error": "Ce prompt est utilisé par des synthèses existantes et ne peut pas être supprimé."}, set()),
])
def test_deleting_a_prompt(prompt_id, status, answered, removed):
    changes = Changes()
    answer = sign_in(ADMIN).delete(f"/api/prompts/{prompt_id}")
    assert (answer.status_code, answer.json()) == (status, answered)
    assert changes.read() == ({}, {}, removed)


def test_deleting_a_prompt_that_does_not_exist():
    changes = Changes()
    assert refusal(sign_in(ADMIN).delete("/api/prompts/99")) == (303, "/")
    assert changes.read() == NOTHING


PROVIDER = {"name": "Neuf", "api_type": "openai", "base_url": "http://new.test/", "api_key_env": "LLM_NEW"}
SAVED = PROVIDER | {"base_url": "http://new.test"}


@pytest.mark.parametrize("path, data, target, changed", [
    ("create", PROVIDER | {"is_active": "true", "default_model": "m"}, "success=created",
     ({("llm_providers", 3): SAVED | {"provider_id": 3, "is_active": True, "default_model": "m"}}, {}, set())),
    ("1/update", PROVIDER, "success=updated", ({}, {("llm_providers", 1): SAVED | {"is_active": False}}, set())),
    ("99/update", PROVIDER, "error=introuvable", NOTHING),
    ("2/delete", {}, "success=deleted", ({}, {}, {("llm_providers", 2)})),
    ("99/delete", {}, "error=introuvable", NOTHING),
    ("1/delete", {}, "error=utilise_par_prompt", NOTHING),
])
def test_saving_a_provider(path, data, target, changed):
    changes = Changes()
    answer = sign_in(ADMIN).post(f"/backend/providers/{path}", data=data)
    assert (answer.status_code, answer.headers["location"]) == (303, f"/backend/providers?{target}")
    assert changes.read() == changed


REFUSED_KEY = ("Nom de variable refusé : majuscules, chiffres et underscores uniquement, "
               "commençant par LLM_ ou finissant par _API_KEY")


@pytest.mark.parametrize("path, data, error", [
    ("create", {"api_key_env": "SECRET_KEY"}, REFUSED_KEY),
    ("create", {"name": "Cloud"}, "Un fournisseur nommé 'Cloud' existe déjà"),
    ("1/update", {"api_key_env": "SECRET_KEY"}, REFUSED_KEY),
    ("1/update", {"name": "Cloud"}, "Un autre fournisseur nommé 'Cloud' existe déjà"),
])
def test_a_provider_that_is_refused_shows_its_form_again(path, data, error):
    changes = Changes()
    answer = sign_in(ADMIN).post(f"/backend/providers/{path}", data=PROVIDER | data)
    assert (answer.status_code, answer.template.name) == (400, "backend/llm/provider_form.html")
    provider = answer.context["provider"]
    assert (plain(provider)["provider_id"] if provider else None) == (1 if path == "1/update" else None)
    assert answer.context["error"] == error
    assert changes.read() == NOTHING


def failing(error):
    def fake(*args, **options):
        raise error
    return fake


BAD_CONFIG = {"ok": False, "error": "Configuration invalide (voir les logs serveur)."}
NO_SERVER = {"ok": False, "error": "Serveur injoignable (voir les logs serveur)."}
UNEXPECTED = {"ok": False, "error": "Erreur inattendue (voir les logs serveur)."}


def two_models(*args, **options):
    return ["a", "b"]


@pytest.mark.parametrize("models, ping, answered", [
    (two_models, lambda provider, model: (True, None, None), {"ok": True, "count": 2, "model": "a"}),
    (lambda provider: [], None, {"ok": True, "count": 0, "warning":
        "Connecté, mais aucun modèle à tester : crédit non vérifié."}),
    (two_models, lambda provider, model: (False, oceens.llm.ERROR_QUOTA, "Crédit épuisé"),
     {"ok": False, "kind": "quota", "error": "Crédit épuisé"}),
    (two_models, lambda provider, model: (False, oceens.llm.ERROR_AUTH, "bad key"),
     {"ok": False, "kind": "auth", "error": "Clé d'API refusée par le fournisseur (voir les logs serveur)."}),
    (failing(oceens.llm.LLMConfigError("x")), None, BAD_CONFIG),
    (failing(Unreachable("x")), None, NO_SERVER),
    (failing(ValueError("x")), None, UNEXPECTED),
    (two_models, failing(oceens.llm.LLMConfigError("x")), BAD_CONFIG),
    (two_models, failing(Unreachable("x")), NO_SERVER),
    (two_models, failing(ValueError("x")), UNEXPECTED),
])
def test_testing_a_provider(monkeypatch, models, ping, answered):
    replace_everywhere(monkeypatch, oceens.llm.list_models, models)
    replace_everywhere(monkeypatch, oceens.llm.ping_generation, ping)
    answer = sign_in(ADMIN).get("/backend/providers/1/test")
    assert (answer.status_code, answer.json()) == (200, answered)


def test_testing_a_provider_that_does_not_exist():
    assert refusal(sign_in(ADMIN).get("/backend/providers/99/test")) == (303, "/")


NEW_PRICE = {"price_id": 3, "model": "new", "flat_cost_min": 0.25, "flat_cost_max": 0.25,
             "input_price_per_mtok": 1.5, "output_price_per_mtok": 0}


@pytest.mark.parametrize("path, data, target, changed", [
    ("prices/save", {"model": " new ", "flat_cost_min": "0,25", "input_price_per_mtok": "1.5"}, "success=enregistre",
     ({("llm_model_prices", 3): NEW_PRICE}, {}, set())),
    ("prices/save", {"model": "small", "price_id": "1", "provider_id": "2", "flat_cost_min": "0.25",
                     "flat_cost_max": "0.5", "input_price_per_mtok": "1", "output_price_per_mtok": "2",
                     "note": " vu "}, "success=enregistre",
     ({}, {("llm_model_prices", 1): {"provider_id": 2, "note": "vu"}}, set())),
    ("prices/save", {"model": " "}, "error=modele_requis", NOTHING),
    ("prices/save", {"model": "new", "flat_cost_min": "-1"}, "error=montant_invalide", NOTHING),
    ("prices/save", {"model": "new", "input_price_per_mtok": "abc"}, "error=montant_invalide", NOTHING),
    ("prices/save", {"model": "new", "flat_cost_min": "2", "flat_cost_max": "1"}, "error=fourchette_inversee",
     NOTHING),
    ("prices/save", {"model": "new", "provider_id": "99"}, "error=fournisseur_introuvable", NOTHING),
    ("prices/save", {"model": "new", "price_id": "99"}, "error=introuvable", NOTHING),
    ("prices/save", {"model": "large"}, "error=tarif_deja_defini", NOTHING),
    ("prices/save", {"model": "small", "provider_id": "1"}, "error=tarif_deja_defini", NOTHING),
    ("prices/1/delete", {}, "success=supprime", ({}, {}, {("llm_model_prices", 1)})),
    ("prices/99/delete", {}, "success=supprime", NOTHING),
    ("settings/rate", {"usd_to_eur": "0"}, "error=taux_invalide", NOTHING),
    ("settings/rate", {"usd_to_eur": "abc"}, "error=taux_invalide", NOTHING),
])
def test_saving_a_price(path, data, target, changed):
    changes = Changes()
    answer = sign_in(ADMIN).post(f"/backend/llm/{path}", data=data)
    assert (answer.status_code, answer.headers["location"]) == (303, f"/backend/llm/prices?{target}")
    assert changes.read() == changed


def test_a_price_in_dollars_is_saved_in_euros_at_the_saved_rate():
    client = sign_in(ADMIN)
    changes = Changes()
    answer = client.post("/backend/llm/settings/rate", data={"usd_to_eur": "0,5"})
    assert (answer.status_code, answer.headers["location"]) == (303, "/backend/llm/prices?success=taux_enregistre")
    client.post("/backend/llm/prices/save", data={
        "model": "new", "flat_cost_min": "0.5", "input_price_per_mtok": "3", "currency": "usd", "note": "vu",
    })
    assert changes.read() == ({
        ("settings", "usd_to_eur_rate"): {"key": "usd_to_eur_rate", "value": "0.5",
                                     "description": "Taux dollar → euro appliqué aux tarifs saisis en dollars."},
        ("llm_model_prices", 3): NEW_PRICE | {
            "note": f"vu — converti de USD au taux 0.5 le {date.today():%d/%m/%Y}"},
    }, {}, set())


def test_every_route_of_the_routers_is_requested(request):
    both = {"test_routes_api.py", "test_routes_pages.py"}
    run = {Path(item.path).name for item in request.session.items}
    if not both <= run or request.config.option.keyword or any("::" in arg for arg in request.config.args):
        pytest.skip("needs every test of the two files")
    routes = [
        (method, context.path, compile_path(context.path)[0], context.endpoint.__module__)
        for context in iter_route_contexts(app.routes)
        for method in getattr(context, "methods", None) or ()
        if getattr(context, "endpoint", None)
    ]
    declared = {(method, path) for method, path, _, module in routes if module.startswith("oceens.routers.")}
    covered = {
        next(((method, path) for method, path, pattern, _ in routes if method == sent and pattern.match(url)), None)
        for sent, url in requested
    }
    assert len(declared) > 40
    assert sorted(declared - covered) == []
