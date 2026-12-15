import sys
from typing import NamedTuple

import pandas as pd
from sqlmodel import Session, select

from oceens.core.database import engine
from oceens.core.teacher_names import stored_teacher_name
from oceens.models import (
    Answer, Module, Option, Program, Question, Section, Submission, Survey, SurveyStatus,
)

TEMPLATE_ID = 1
USAGE = "SYLLABUS_FILE FORMS_FILE PROGRAM SEMESTER SCHOOL_YEAR"
UNUSED_COLUMNS = [
    "Id", "Heure de début", "Heure de fin", "Adresse de messagerie", "Nom", "Total points", "Quiz feedback",
]


class ImportRefused(Exception):
    pass


class AskedQuestion(NamedTuple):
    question_id: int
    option_ids: dict[str, int]


class SectionQuestions(NamedTuple):
    satisfaction: AskedQuestion
    dissatisfaction: AskedQuestion
    why_dissatisfied: AskedQuestion
    why_satisfied: AskedQuestion


class Evaluated(NamedTuple):
    module_id: int | None = None
    teacher: str | None = None


def find_question(session, section_type, question_type, text=""):
    question = session.exec(
        select(Question)
        .join(Section, Section.section_id == Question.section_id)
        .where(
            Section.template_id == TEMPLATE_ID,
            Section.section_type == section_type,
            Question.question_type == question_type,
            Question.text_fr.contains(text),
        )
        .order_by(Question.question_id)
    ).first()
    if question is None:
        raise ImportRefused(
            f"ERROR: No question {question_type} \"{text}\" in the sections {section_type} of template {TEMPLATE_ID}."
        )
    option_ids = {}
    for option in session.exec(
        select(Option).where(Option.question_id == question.question_id).order_by(Option.option_id)
    ):
        option_ids.setdefault(option.text_fr, option.option_id)
    return AskedQuestion(question.question_id, option_ids)


def find_section_questions(session, section_type):
    return SectionQuestions(
        satisfaction=find_question(session, section_type, "QCU_Satisfaction"),
        dissatisfaction=find_question(session, section_type, "QCM_Insatisfaction"),
        why_dissatisfied=find_question(session, section_type, "Question_ouverte", "pas satisfait"),
        why_satisfied=find_question(session, section_type, "Question_ouverte", "êtes satisfait"),
    )


def french_text(bilingual):
    return bilingual.split("/")[0].strip()


def save_answer(session, submission_id, question, evaluated, option_id=None, value=None):
    session.add(Answer(
        submission_id=submission_id,
        question_id=question.question_id,
        option_id=option_id,
        value=value,
        module_id=evaluated.module_id,
        teacher=stored_teacher_name(evaluated.teacher),
    ))


def save_single_choices(session, column, question, submission_ids, evaluated):
    for index, choice in column.items():
        option_id = question.option_ids.get(french_text(choice))
        save_answer(session, submission_ids[index], question, evaluated, option_id=option_id)


def save_multiple_choices(session, column, question, submission_ids, evaluated):
    for index, choices in column.dropna().items():
        for choice in choices.split(";"):
            option_id = question.option_ids.get(french_text(choice))
            if choice and option_id is not None:
                save_answer(session, submission_ids[index], question, evaluated, option_id=option_id)


def save_texts(session, column, question, submission_ids, evaluated):
    for index, text in column.dropna().items():
        save_answer(session, submission_ids[index], question, evaluated, value=text)


def save_section(session, df, first_column, questions, submission_ids, evaluated=Evaluated()):
    place = df.columns.get_loc(first_column)
    columns = [df[df.columns[place + offset]] for offset in range(4)]
    save_single_choices(session, columns[0], questions.satisfaction, submission_ids, evaluated)
    save_multiple_choices(session, columns[1], questions.dissatisfaction, submission_ids, evaluated)
    save_texts(session, columns[2], questions.why_dissatisfied, submission_ids, evaluated)
    save_texts(session, columns[3], questions.why_satisfied, submission_ids, evaluated)


def save_attendance(session, df, first_column, question, submission_ids, evaluated):
    previous_column = df.columns[df.columns.get_loc(first_column) - 1]
    if "avez-vous" in previous_column.casefold():
        save_single_choices(session, df[previous_column].dropna(), question, submission_ids, evaluated)
        return
    for submission_id in submission_ids:
        save_answer(session, submission_id, question, evaluated, option_id=question.option_ids["Oui"])


def save_attendance_of_chosen_teacher(session, df, question, submission_ids, evaluated):
    last_submission_id = submission_ids[df.index[-1]]
    for _ in df.index:
        save_answer(session, last_submission_id, question, evaluated, option_id=question.option_ids["Oui"])


def create_survey(session, program, semester, school_year):
    if not session.exec(select(Program).where(Program.code == program)).first():
        raise ImportRefused(f"Le code {program} n'existe pas dans la base Program. Merci de vérifier.")
    survey = session.exec(
        select(Survey).where(
            Survey.program == program, Survey.semester == semester, Survey.school_year == school_year
        )
    ).first()
    if survey is not None:
        raise ImportRefused(
            f"Un sondage existe déjà pour la même formation/même semestre/même année.\nid:{survey.survey_id}"
        )
    survey = Survey(
        template_id=TEMPLATE_ID, program=program, semester=semester, school_year=school_year,
        status=SurveyStatus.CLOSED,
    )
    session.add(survey)
    session.flush()
    return survey.survey_id


def import_modules(session, syllabus_file, survey_id):
    modules = {}
    for _, row in pd.read_excel(syllabus_file).iterrows():
        module = Module(
            name=row["name"].strip(),
            teacher=stored_teacher_name(row["teachers"].strip()),
            ue=row["ue"].strip(),
            one_teacher_in_list=int(row["one_teacher_in_list"]),
            survey_id=survey_id,
        )
        session.add(module)
        session.flush()
        modules[module.name] = module
    return list(modules.values())


def import_submissions(session, df, survey_id):
    submissions = [
        Submission(survey_id=survey_id, created_at=finished_at.strftime("%Y-%m-%d %X"))
        for finished_at in df["Heure de fin"]
    ]
    session.add_all(submissions)
    session.flush()
    return [submission.submission_id for submission in submissions]


def keep_answer_columns(df):
    for unused in ("Feedback -", "Points -", "Grade posted time"):
        df = df[df.columns.drop(list(df.filter(regex=unused)))]
    try:
        return df[df.columns.drop(UNUSED_COLUMNS)]
    except KeyError as missing:
        print(f"{missing}")
        return df


def columns_about(df, *words):
    return [column for column in df.columns if all(word in column for word in words)]


def import_general_sections(session, df, submission_ids):
    for section_type, subject in (("C", "expérience étudiante"), ("P", "formation")):
        questions = find_section_questions(session, section_type)
        save_section(session, df, columns_about(df, subject, "campus")[0], questions, submission_ids)


def import_module_sections(session, df, modules, submission_ids):
    questions = find_section_questions(session, "ME")
    attendance = find_question(session, "ME", "QCU_Attendance")
    for module in modules:
        import_teachers = import_chosen_teachers if module.one_teacher_in_list else import_named_teachers
        import_teachers(session, df, module, questions, attendance, submission_ids)


def import_chosen_teachers(session, df, module, questions, attendance, submission_ids):
    names = df.columns.str
    choices = df.columns[
        names.contains(module.name, case=False)
        & (names.contains("quel", case=False) | names.contains("qui", case=False))
    ]
    if choices.empty:
        raise ImportRefused(
            f"ERROR: No question found for {module.name} avec mot clef \"quel\" ou \"qui\"."
            " Please check the syllabus or the forms."
        )
    chosen = df[choices[0]].str.casefold()
    first_column = df.columns[df.columns.get_loc(choices[0]) + 1]
    for teacher in module.teacher.split(","):
        teacher = teacher.strip()
        rows = df[chosen == teacher.casefold()]
        if rows.empty:
            raise ImportRefused(
                f"ERROR : Teacher |{teacher.casefold()}| not found in the answers of |{choices[0]}|\n{chosen.unique()}"
            )
        evaluated = Evaluated(module.module_id, teacher)
        save_section(session, rows, first_column, questions, submission_ids, evaluated)
        save_attendance_of_chosen_teacher(session, rows, attendance, submission_ids, evaluated)


def import_named_teachers(session, df, module, questions, attendance, submission_ids):
    names = df.columns.str
    for teacher in module.teacher.split(","):
        teacher = teacher.strip()
        columns = df.columns[names.contains(module.name, case=False) & names.contains(teacher, case=False)]
        if columns.empty:
            raise ImportRefused(
                f"ERROR: No question found for {module.name} / {teacher}. Please check the syllabus or the forms."
            )
        evaluated = Evaluated(module.module_id, teacher)
        save_section(session, df, columns[0], questions, submission_ids, evaluated)
        save_attendance(session, df, columns[0], attendance, submission_ids, evaluated)


def import_answers(session, forms_file, survey_id, modules):
    df = pd.read_excel(forms_file)
    submission_ids = import_submissions(session, df, survey_id)
    df = keep_answer_columns(df)
    import_general_sections(session, df, submission_ids)
    import_module_sections(session, df, modules, submission_ids)


def main(arguments):
    if len(arguments) < 5:
        print(f"{sys.argv[0]} {USAGE}")
        return 0
    syllabus_file, forms_file, program, semester, school_year = arguments[:5]
    with Session(engine) as session:
        try:
            survey_id = create_survey(session, program, semester, school_year)
            modules = import_modules(session, syllabus_file, survey_id) if syllabus_file else []
            if not forms_file:
                return 0
            import_answers(session, forms_file, survey_id, modules)
        except ImportRefused as refusal:
            print(refusal)
            return 1
        session.commit()
    print(f"Nouveau sondage publié. (id:{survey_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
