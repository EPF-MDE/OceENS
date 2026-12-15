import pytest
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine, select

from oceens import questionnaires
from oceens.core.teacher_names import normalise_stored_teacher_names, stored_teacher_name
from oceens.models import Answer, Module, Summary, User, Respondent
from tests.results_survey import results_rows

TABLES = ("modules", "answers", "summaries")


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(results_rows())
        session.add_all([
            Module(module_id=21, name="Chimie", teacher="anna dupont, ÉRIC blanc"),
            Module(module_id=22, name="Dessin", teacher=None),
            Answer(submission_id=11, module_id=21, teacher="ÉRIC blanc", question_id=27, value="Net"),
            Answer(submission_id=12, module_id=21, teacher="éric BLANC", question_id=27, value="Flou"),
            Answer(submission_id=12, module_id=21, teacher="", question_id=27, value="Vide"),
            Summary(survey_id=7, module_id=21, teacher="ÉRIC blanc", question_id=27, http_status=200, summary_text="A"),
            Summary(survey_id=7, module_id=21, teacher="éric BLANC", question_id=27, http_status=0),
        ])
        session.commit()
    return engine


def dump(engine):
    with engine.connect() as connection:
        return {
            table: [tuple(row) for row in connection.execute(text(f"SELECT * FROM {table} ORDER BY 1"))]
            for table in SQLModel.metadata.tables
        }


def test_the_stored_names_take_one_form_and_every_row_stays(database):
    before = dump(database)
    normalise_stored_teacher_names(database)
    after = dump(database)

    assert {table: len(rows) for table, rows in after.items()} == {table: len(rows) for table, rows in before.items()}
    assert {table for table in after if after[table] != before[table]} == set(TABLES)
    place = {table: list(SQLModel.metadata.tables[table].columns.keys()).index("teacher") for table in TABLES}
    for table in TABLES:
        for old, new in zip(before[table], after[table], strict=True):
            name = old[place[table]]
            expected = name.title() if name else name
            assert new == (*old[:place[table]], expected, *old[place[table] + 1:])


def test_a_second_run_changes_nothing(database):
    normalise_stored_teacher_names(database)
    once = dump(database)
    normalise_stored_teacher_names(database)
    assert dump(database) == once


def test_each_summary_finds_the_answers_of_every_variant(database):
    normalise_stored_teacher_names(database)
    with Session(database) as session:
        for summary in session.exec(select(Summary).where(Summary.module_id == 21)).all():
            assert session.exec(select(Answer.value).where(
                Answer.module_id == summary.module_id, Answer.teacher == summary.teacher,
            ).order_by(Answer.answer_id)).all() == ["Net", "Flou"]


def test_an_answer_is_saved_under_the_stored_form(database):
    with Session(database) as session:
        session.add(User(user_id=1, mail="lea.martin@epfedu.fr"))
        session.add(Respondent(survey_id=7, user_id=1))
        session.execute(text("UPDATE surveys SET status = 1"))
        session.commit()
        questionnaires.submit_answers(session, 7, "lea.martin@epfedu.fr", [
            questionnaires.NewAnswer(question_id=27, value="Bien", module_id=21, teacher="éric blanc"),
        ])
        assert session.exec(select(Answer.teacher).where(Answer.value == "Bien")).all() == ["Éric Blanc"]


@pytest.mark.parametrize("name", ["Emre YİĞİT", "ŉ'Dour", "Éric BLANC", "", None])
def test_the_stored_form_is_stable(name):
    once = stored_teacher_name(name)
    assert stored_teacher_name(once) == once


@pytest.mark.parametrize("name, repaired", [
    ("FranÃ§ois HÃ©rault", "François Hérault"),
    ("JÃ©rÃ´me NOÃ«L", "Jérôme Noël"),
    ("françois hérault", "François Hérault"),
    ("FRANÇOIS", "François"),
    ("JOÃO", "João"),
    ("ângela", "Ângela"),
    ("ANDRÉ–MARIE", "André–Marie"),
])
def test_a_damaged_name_is_repaired_before_its_case_changes(database, name, repaired):
    with database.begin() as connection:
        for table in TABLES:
            connection.execute(text(f"UPDATE {table} SET teacher = :name WHERE module_id = 21"), {"name": name})
    normalise_stored_teacher_names(database)
    with database.connect() as connection:
        for table in TABLES:
            assert set(connection.execute(
                text(f"SELECT teacher FROM {table} WHERE module_id = 21")
            ).scalars()) == {repaired}


def test_a_newly_typed_name_is_not_repaired():
    assert stored_teacher_name("FranÃ§ois") == "FranÃ§ois".title()


def test_each_table_is_rewritten_in_one_statement(database):
    statements = []
    database.dispose()
    event.listen(database, "connect", lambda connection, _: connection.set_trace_callback(statements.append))
    normalise_stored_teacher_names(database)
    assert len([statement for statement in statements if statement.startswith("UPDATE")]) == len(TABLES)


@pytest.mark.parametrize("name", [
    "FranÃ§ois Roy, Éric Blanc",
    "Ã‰ric Blanc",
    "FranÃ\x83Â§ois Roy",
    "FranÃƒÂ§ois Roy",
    "Jeanne dâ€™arc",
])
def test_a_name_still_damaged_after_the_repair_is_left_as_stored(database, name):
    with database.begin() as connection:
        for table in TABLES:
            connection.execute(text(f"UPDATE {table} SET teacher = :name WHERE module_id = 21"), {"name": name})
    normalise_stored_teacher_names(database)
    with database.connect() as connection:
        for table in TABLES:
            assert set(connection.execute(
                text(f"SELECT teacher FROM {table} WHERE module_id = 21")
            ).scalars()) == {name}
