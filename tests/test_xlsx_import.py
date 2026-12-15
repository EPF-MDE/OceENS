import json
from datetime import datetime

import pandas as pd
import pytest
from sqlmodel import Session, SQLModel, func, select

from oceens.core.database import engine
from oceens.core.seed import seed_all_if_necessary
from oceens.models import Answer, Module, Option, Question, Submission, Survey
from oceens.survey_loader_from_xlsx import main
from tests.results_survey import RECORDED

VERY, RATHER_NOT = "Très satisfait / Very satisfied", "Plutôt insatisfait / Rather dissatisfied"

SYLLABUS = [
    {"name": " Algèbre ", "teachers": "anna dupont", "ue": "Maths", "one_teacher_in_list": 0},
    {"name": "Optique", "teachers": "Zoé ROY, tom petit", "ue": "Physique", "one_teacher_in_list": 1},
    {"name": "Anglais", "teachers": "Max Morin", "ue": "Langues", "one_teacher_in_list": 0},
]


def evaluation(subject, satisfaction, dissatisfied_with, why_not, why):
    return {
        f"Dans l'ensemble, pour {subject} ?": satisfaction,
        f"Insatisfaction {len(subject)} {subject[-9:]}": dissatisfied_with,
        f"Pourquoi pas {len(subject)} {subject[-9:]}": why_not,
        f"Pourquoi {len(subject)} {subject[-9:]}": why,
    }


def forms_answers():
    nothing = [None] * 4
    columns = {
        "Id": [1, 2, 3, 4],
        "Heure de début": ["", "", "", ""],
        "Heure de fin": [datetime(2025, 1, day, 10, 30) for day in (6, 7, 8, 9)],
        "Adresse de messagerie": ["anonymous"] * 4,
        "Nom": nothing,
        "Total points": nothing,
        "Quiz feedback": nothing,
        "Points - Optique": nothing,
        "Feedback - Optique": nothing,
        **evaluation("votre expérience étudiante sur le campus", [VERY, RATHER_NOT, "Inconnu", VERY],
                     [None, "La scolarité / Registry;Autre chose;", None, None],
                     [None, "Trop loin", None, None], ["Lumineux", None, None, "Calme"]),
        **evaluation("la formation sur ce campus", [VERY] * 4, nothing, nothing, ["Riche", None, None, None]),
        "Avez-vous suivi Algèbre ?": ["Oui / Yes", "Non / No", None, "Oui / Yes"],
        **evaluation("Algèbre avec Anna Dupont", [VERY, VERY, RATHER_NOT, VERY],
                     [None, None, "L'organisation des séances / Organisation", None],
                     [None, None, "Confus", None], ["Clair", None, None, None]),
        "Quel enseignant aviez-vous en Optique ?": ["zoé roy", "Tom Petit", "Zoé Roy", None],
        **evaluation("ce cours", [VERY, RATHER_NOT, VERY, None], nothing,
                     [None, "Rapide", None, None], ["Vivant", None, None, None]),
        **evaluation("Anglais avec Max Morin", [VERY] * 4, nothing, nothing, [None, "Utile", None, None]),
    }
    return pd.DataFrame(columns)


def run_import(syllabus, forms, program="MAE5", semester="S9"):
    return main([str(syllabus), str(forms), program, semester, "2030-2031"])


@pytest.fixture(scope="module", autouse=True)
def database():
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    seed_all_if_necessary()
    yield
    SQLModel.metadata.drop_all(engine)


@pytest.fixture
def workbooks(tmp_path):
    def write(syllabus=SYLLABUS, forms=None):
        paths = tmp_path / "syllabus.xlsx", tmp_path / "forms.xlsx"
        pd.DataFrame(syllabus).to_excel(paths[0], index=False)
        (forms_answers() if forms is None else forms).to_excel(paths[1], index=False)
        return paths
    return write


def imported_rows(semester):
    with Session(engine) as session:
        survey = session.exec(select(Survey).where(Survey.semester == semester)).one()
        modules = session.exec(select(Module).where(Module.survey_id == survey.survey_id)).all()
        submissions = session.exec(select(Submission).where(Submission.survey_id == survey.survey_id)).all()
        places = {row.submission_id: place for place, row in enumerate(submissions)}
        names = {module.module_id: module.name for module in modules}
        answers = session.exec(
            select(Answer, Question.text_fr, Option.text_fr)
            .join(Question, Question.question_id == Answer.question_id)
            .join(Option, Option.option_id == Answer.option_id, isouter=True)
            .where(Answer.submission_id.in_(places)).order_by(Answer.answer_id)
        ).all()
        return {
            "survey": [survey.template_id, survey.program, survey.school_year, survey.status],
            "modules": [[m.name, m.teacher, m.ue, m.one_teacher_in_list] for m in modules],
            "submissions": [row.created_at for row in submissions],
            "answers": [
                [places[a.submission_id], a.question_id, question, names.get(a.module_id), a.teacher, option, a.value]
                for a, question, option in answers
            ],
        }


def number_of_rows():
    with Session(engine) as session:
        return [session.exec(select(func.count()).select_from(m)).one() for m in (Survey, Module, Submission, Answer)]


def lines(rows):
    return {key: [json.dumps(row, ensure_ascii=False) for row in value] for key, value in rows.items()}


def test_the_rows_of_an_imported_survey(workbooks, capsys):
    assert run_import(*workbooks(), semester="S9") == 0
    assert "Nouveau sondage publié. (id:" in capsys.readouterr().out
    recorded = json.loads((RECORDED / "xlsx_import.json").read_text(encoding="utf-8"))
    assert lines(imported_rows("S9")) == recorded


def test_attendance_as_issue_207_describes_it(workbooks):
    assert run_import(*workbooks(), semester="S8") == 0
    attendance = [
        (module, teacher, place, option)
        for place, question, _, module, teacher, option, _ in imported_rows("S8")["answers"] if question == 11
    ]
    assert attendance == [
        ("Algèbre", "Anna Dupont", 0, "Oui"), ("Algèbre", "Anna Dupont", 1, "Non"), ("Algèbre", "Anna Dupont", 3, "Oui"),
        ("Optique", "Zoé Roy", 2, "Oui"), ("Optique", "Zoé Roy", 2, "Oui"),
        ("Optique", "Tom Petit", 1, "Oui"),
        *[("Anglais", "Max Morin", place, "Oui") for place in range(4)],
    ]


@pytest.mark.parametrize("change, message", [
    ({"program": "NOPE"}, "Le code NOPE n'existe pas dans la base Program."),
    ({"syllabus": [{**SYLLABUS[0], "teachers": "Absent"}]}, "ERROR: No question found for Algèbre / Absent."),
    ({"syllabus": [{**SYLLABUS[1], "name": "Chimie"}]}, "ERROR: No question found for Chimie avec mot clef"),
    ({"syllabus": [{**SYLLABUS[1], "teachers": "Absent"}]}, "ERROR : Teacher |absent| not found in the answers of"),
])
def test_an_import_that_is_refused_saves_nothing(workbooks, capsys, change, message):
    before = number_of_rows()
    files = workbooks(**{key: value for key, value in change.items() if key == "syllabus"})
    assert run_import(*files, program=change.get("program", "MAE5"), semester="S7") == 1
    assert message in capsys.readouterr().out
    assert number_of_rows() == before


def test_a_survey_is_imported_once(workbooks, capsys):
    files = workbooks()
    assert run_import(*files, semester="S6") == 0
    before = number_of_rows()
    assert run_import(*files, semester="S6") == 1
    assert "Un sondage existe déjà" in capsys.readouterr().out
    assert number_of_rows() == before
