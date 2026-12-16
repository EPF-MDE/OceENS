from collections import defaultdict
from typing import Any, Dict, List, NamedTuple, Optional
import logging

from sqlmodel import Session, func, select

from oceens.core.database import engine
from oceens.models import (
    Answer,
    Module,
    Option,
    Program,
    Question,
    Respondent,
    Section,
    Stat,
    Submission,
    Survey,
    SurveyStatus,
    Summary,
    StatValue,
)

logger = logging.getLogger("uvicorn.error")


def bilingual_text(text_fr: Optional[str], text_en: Optional[str]) -> str:
    return (
        f'<text class="text_fr">{text_fr}</text> <text class="text_en">{text_en}</text>'
    )


def _to_nps_score(value: Any) -> Optional[int]:
    try:
        score = float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None

    if not score.is_integer() or not 0 <= score <= 10:
        return None
    return int(score)


def _add_recommendation_response(container: Dict[str, Any], value: Any) -> None:
    score = _to_nps_score(value)
    if score is None:
        return

    container["nps_response_count"] = container.get("nps_response_count", 0) + 1
    if score >= 9:
        category = "nps_promoter_count"
    elif score >= 7:
        category = "nps_passive_count"
    else:
        category = "nps_detractor_count"
    container[category] = container.get(category, 0) + 1


def _calculate_nps(container: Dict[str, Any]) -> Optional[float]:
    response_count = container.get("nps_response_count", 0)
    if not response_count:
        return None

    promoters = container.get("nps_promoter_count", 0)
    detractors = container.get("nps_detractor_count", 0)
    return 100 * (promoters - detractors) / response_count


def _calculate_satisfaction_score(
    section: Dict[str, Any], submissions_count: int
) -> Optional[float]:
    if submissions_count <= 0 or "satisfaction_count" not in section:
        return None
    return 100 * section["satisfaction_count"] / submissions_count


def _calculate_survey_stats(
    sections: Dict[str, Dict[str, Any]], submissions_count: int, session: Session, names_by_type: Dict[str, List[str]], survey_id: int
) -> None:
    stats = session.exec(select(Stat)).all()

    for stat in stats:
        if stat.section_type in names_by_type:
            for section_name in names_by_type[stat.section_type]:
                if stat.section_type == "C" or stat.section_type == "P":
                    score = _calculate_satisfaction_score(sections[section_name], submissions_count)
                elif stat.section_type == "R":
                    score = _calculate_nps(sections[section_name])
                if score is not None:
                    sv = StatValue(survey_id=survey_id,
                                name=stat.name,
                                value=round(score, 1)
                                )
                    session.merge(sv)
    session.commit()


def _build_question(container, row, teacher, program, options, seen_submissions):
    question = container["questions"].get(row.question_id)
    if question is None:
        texts = options.texts_by_question.get(row.question_id)
        question = container["questions"][row.question_id] = {
            "text": bilingual_text(
                _replace_brackets_in_question(row.question_text_fr, program, row),
                _replace_brackets_in_question(row.question_text_en, program, row),
            ),
            "question_type": row.question_type,
            "question_submissions_count": 0,
            "is_positive": [],
            "histo": defaultdict(int) if texts is None else dict.fromkeys(texts, 0),
        }

    submission = (row.module_name, teacher, row.question_id, row.submission_id)
    if submission not in seen_submissions:
        seen_submissions.add(submission)
        question["question_submissions_count"] += 1

    option = options.by_id[row.option_id] if row.option_id else None
    if row.question_type == "QCU_Satisfaction":
        container.setdefault("satisfaction_count", 0)
        container.setdefault("satisfaction_responses_count", 0)
        if options.by_id[row.option_id].is_positive:
            container["satisfaction_count"] += 1
        container["satisfaction_responses_count"] += 1
    if row.question_type == "NPS":
        _add_recommendation_response(container, row.answer_value)
    if row.question_type == "QCU_Attendance":
        container.setdefault("attendance_count", 0)
        if options.by_id[row.option_id].text_fr == "Oui":
            container["attendance_count"] += 1

    if option is None:
        question["histo"][row.answer_value] += 1
        return
    question["histo"][option.text_fr] += 1
    if option.is_positive and option.text_fr not in question["is_positive"]:
        question["is_positive"].append(option.text_fr)


def _replace_brackets_in_question(question, program, row):
    if "[" in question:
        if program["campus"]:
            question = question.replace("[CAMPUS]", program["campus"])
        if program["name"]:
            question = question.replace("[FORMATION]", program["name"])
        if row.teacher:
            question = question.replace("[ENSEIGNANT]", row.teacher)
        if row.module_name:
            question = question.replace("[MODULE]", row.module_name)
    return question


def _find_survey(session: Session, survey_id: int):
    return session.exec(
        select(Survey, Program)
        .join(Program, Program.code == Survey.program, isouter=True)
        .where(Survey.survey_id == survey_id)
    ).first()


def _describe_survey(survey: Survey, program: Optional[Program]) -> Dict[str, Any]:
    campus = program.campus if program else ""
    return {
        "survey": {
            "survey_id": survey.survey_id,
            "template_id": survey.template_id,
            "program": survey.program,
            "campus": campus,
            "semester": survey.semester,
            "school_year": survey.school_year,
            "status": survey.status,
        },
        "program": {
            "code": survey.program,
            "name": program.name if program else survey.program,
            "campus": campus,
        },
    }


def _count_participation(session: Session, survey_id: int) -> Dict[str, int]:
    respondents = session.exec(
        select(
            func.count(Respondent.user_id).label("invited"),
            func.count(Respondent.submission_date).label("answered"),
        ).where(Respondent.survey_id == survey_id)
    ).one()
    submissions = session.exec(
        select(func.count(Submission.submission_id)).where(
            Submission.survey_id == survey_id
        )
    ).one()
    return {
        "respondents_count": respondents.invited,
        "answers_count": respondents.answered,
        "submissions_count": submissions,
    }


class _Options(NamedTuple):
    by_id: Dict[int, Option]
    texts_by_question: Dict[int, List[str]]


def _load_options(session: Session) -> _Options:
    options = _Options({}, {})
    for option in session.exec(select(Option).order_by(Option.option_id)).all():
        options.by_id[option.option_id] = option
        options.texts_by_question.setdefault(option.question_id, []).append(option.text_fr)
    return options


def _load_answers(session: Session, survey_id: int):
    return session.exec(
        select(
            Answer.submission_id,
            Answer.question_id,
            Answer.teacher,
            Answer.option_id,
            Answer.value.label("answer_value"),
            Section.name.label("section_name"),
            Section.section_type,
            Question.question_type,
            Question.text_fr.label("question_text_fr"),
            Question.text_en.label("question_text_en"),
            Module.ue,
            Module.name.label("module_name"),
        )
        .join(Submission, Submission.submission_id == Answer.submission_id)
        .join(Question, Question.question_id == Answer.question_id)
        .join(Section, Section.section_id == Question.section_id)
        .join(Module, Module.module_id == Answer.module_id, isouter=True)
        .where(Submission.survey_id == survey_id)
        .order_by(
            Section.order,
            Module.ue,
            Module.name,
            Answer.teacher,
            Question.question_id,
            Answer.option_id,
        )
    ).all()


def _group_answers_by_section(answers, program, options: _Options):
    sections = {}
    names_by_type = defaultdict(list)
    seen_submissions = set()

    for row in answers:
        section = sections.setdefault(row.section_name, {})
        section["section_type"] = row.section_type
        names_by_type[row.section_type].append(row.section_name)

        if row.section_type == "ME":
            module = section.setdefault("modules", {}).setdefault(
                row.module_name, {"ue": row.ue, "teachers": {}}
            )
            if not row.teacher:
                continue
            teacher = row.teacher.title()
            container = module["teachers"].setdefault(teacher, {"questions": {}})
        elif row.section_type == "R":
            if row.question_type == "NPS":
                _add_recommendation_response(section, row.answer_value)
            continue
        else:
            teacher = row.teacher.title() if row.teacher else row.teacher
            if "questions" not in section:
                section = sections[row.section_name] = {"questions": {}}
            container = section

        _build_question(container, row, teacher, program, options, seen_submissions)

    return sections, names_by_type


def _attach_summaries(session: Session, survey_id: int, sections: Dict[str, Any]) -> None:
    rows = session.exec(
        select(
            Summary,
            Section.name.label("section_name"),
            Module.name.label("module_name"),
        )
        .select_from(Summary)
        .join(Module, Module.module_id == Summary.module_id, isouter=True)
        .join(Question, Question.question_id == Summary.question_id)
        .join(Section, Section.section_id == Question.section_id)
        .where(Summary.http_status == 200, Summary.survey_id == survey_id)
    ).all()

    for row in rows:
        summary = row.Summary
        if summary.module_id:
            question = (
                sections.get(row.section_name, {})
                .get("modules", {})
                .get(row.module_name, {})
                .get("teachers", {})
                .get(summary.teacher.title() if summary.teacher else None, {})
                .get("questions", {})
                .get(summary.question_id)
            )
        else:
            question = sections[row.section_name]["questions"][summary.question_id]
        if question is None:
            logger.warning(
                "Synthèse %s ignorée : question %s introuvable "
                "(section=%s, module=%s, enseignant=%r)",
                summary.summary_id,
                summary.question_id,
                row.section_name,
                row.module_name,
                summary.teacher,
            )
            continue
        question["summary"] = {
            "text": summary.summary_text,
            "metadata": summary.metadata_text,
        }


def _describe_recommendation(sections: Dict[str, Any]) -> Dict[str, Any]:
    section = next(
        (
            section
            for section in sections.values()
            if section.get("section_type") == "R"
        ),
        {},
    )
    return {
        "score": _calculate_nps(section),
        "count": section.get("nps_response_count", 0),
        "promoters": section.get("nps_promoter_count", 0),
        "passives": section.get("nps_passive_count", 0),
        "detractors": section.get("nps_detractor_count", 0),
    }


def get_visualisation_context(survey_id: int) -> Optional[Dict[str, Any]]:
    with Session(engine) as session:
        found = _find_survey(session, survey_id)
        if found is None:
            return None
        survey, program = found

        context = _describe_survey(survey, program)
        context.update(_count_participation(session, survey_id))

        sections, names_by_type = _group_answers_by_section(
            _load_answers(session, survey_id), context["program"], _load_options(session)
        )
        _attach_summaries(session, survey_id, sections)
        context["sections"] = sections
        context["recommendation"] = _describe_recommendation(sections)

        if survey.status != SurveyStatus.OPEN:
            _calculate_survey_stats(
                sections, context["submissions_count"], session, names_by_type, survey_id
            )

    return context
