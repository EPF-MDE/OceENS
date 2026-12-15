from dataclasses import dataclass

from sqlmodel import Session, case, func, select

from oceens.dashboards._filters import SurveyFilters, available_programs, filter_surveys
from oceens.dashboards._stats import get_avg_stats, get_stats_by_survey
from oceens.models import (
    SUMMARY_WAITING, Program, Prompt, Respondent, Submission, Summary, Survey, SurveyStatus,
)


@dataclass(frozen=True)
class SurveyBoard:
    surveys: list[dict]
    stats_by_survey: dict[int, dict]
    avg_stats: dict[str, dict]
    available_school_years: list[str]
    available_programs: list[dict]
    programs: list[dict]
    campuses: list[str]
    prompts: list[dict]
    summaries: dict[int, dict]


def survey_board(
    session: Session,
    programs: list[str] | None,
    filters: SurveyFilters,
    *,
    results_only: bool = False,
) -> SurveyBoard:
    db_programs = session.exec(select(Program)).all()
    in_scope = _surveys_in_scope(session, programs, db_programs)

    surveys = in_scope
    if results_only:
        surveys = [
            s for s in surveys if s["is_closed"] and s["respondents_count"] > 0
        ]
    surveys = filter_surveys(surveys, filters)

    return SurveyBoard(
        surveys=surveys,
        stats_by_survey=get_stats_by_survey(session, surveys),
        avg_stats=get_avg_stats(session, surveys),
        available_school_years=sorted(
            {s["school_year"] for s in in_scope if s["school_year"]}, reverse=True
        ),
        available_programs=available_programs(in_scope),
        programs=[
            {"code": p.code, "name": p.name, "campus": p.campus} for p in db_programs
        ],
        campuses=sorted({p.campus for p in db_programs if p.campus}),
        prompts=[
            {"prompt_id": p.prompt_id, "description": p.description}
            for p in session.exec(select(Prompt)).all()
        ],
        summaries=_summaries_progress(session),
    )


def _surveys_in_scope(
    session: Session, programs: list[str] | None, db_programs: list[Program]
) -> list[dict]:
    query = (
        select(
            Survey,
            func.count(Respondent.user_id),
            func.count(Respondent.submission_date),
        )
        .join(Respondent, Survey.survey_id == Respondent.survey_id, isouter=True)
        .group_by(Survey.survey_id)
        .order_by(Survey.survey_id.desc())
    )
    if programs is not None:
        query = query.where(Survey.program.in_(programs))

    submissions_count = dict(
        session.exec(
            select(Submission.survey_id, func.count(Submission.submission_id))
            .group_by(Submission.survey_id)
        ).all()
    )
    program_by_code = {p.code: p for p in db_programs}
    missing_campus = "Campus not found" if programs is None else None

    surveys = []
    for survey, respondents_count, answers_count in session.exec(query).all():
        program = program_by_code.get(survey.program)
        surveys.append(
            {
                "survey_id": survey.survey_id,
                "program": survey.program,
                "program_name": program.name if program else survey.program,
                "campus": program.campus if program else missing_campus,
                "semester": survey.semester,
                "school_year": survey.school_year,
                "is_closed": survey.status != SurveyStatus.OPEN,
                "is_draft": survey.status == SurveyStatus.DRAFT,
                "is_generating": survey.status == SurveyStatus.GENERATING,
                "respondents_count": respondents_count,
                "answers_count": answers_count,
                "submissions_count": submissions_count.get(survey.survey_id, 0),
            }
        )
    return surveys


def _summaries_progress(session: Session) -> dict[int, dict]:
    failed = case((Summary.http_status == SUMMARY_WAITING, 0), (Summary.http_status == 200, 0), else_=1)
    rows = session.exec(
        select(
            Summary.survey_id,
            func.count(Summary.summary_id),
            func.count(Summary.summary_text),
            func.sum(failed),
        ).group_by(Summary.survey_id)
    ).all()
    return {
        survey_id: {
            "summaries_count": count,
            "summaries_done": done,
            "summaries_error": errors,
        }
        for survey_id, count, done, errors in rows
    }
