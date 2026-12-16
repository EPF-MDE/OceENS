from collections.abc import Callable
from typing import List
from fastapi import Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlmodel import Session, func, select
from oceens.core.auth import get_current_user
from oceens.core.database import SessionDep
from oceens.models import Program, Respondent, Role, Survey, User
from oceens.core.dependencies import logger
from oceens.core.roles import is_admin, parse_role_scopes, role_name


VALID_ROLES = {
    "admin",
    "student",
    "program_manager",
    "facilitator",
    "campus_manager",
}


class AccessRefused(Exception):
    def __init__(self, response: Response):
        super().__init__("access refused")
        self.response = response


def check_role(roles: list[str], allowed_roles: list[str]):
    logger.info("CHECK %s %s", roles, allowed_roles)
    return any(role_name(role) in allowed_roles for role in roles)


def signed_in_user(
    request: Request, session: Session
) -> tuple[dict | None, list[str]]:
    user = get_current_user(request)
    if not user:
        return None, []

    roles_query = session.exec(
        select(func.group_concat(Role.role))
        .join(User, Role.user_id == User.user_id, isouter=True)
        .where(User.mail == user["email"].casefold())
    ).first()
    return user, roles_query.split(",") if roles_query else ["student"]


def require_roles(
    request: Request, session: Session, allowed_roles: list[str], refusal: Response
) -> tuple[dict, list[str]]:
    user, roles = signed_in_user(request, session)
    if not user or not check_role(roles, allowed_roles):
        raise AccessRefused(refusal)
    return user, roles


def redirect_home(request: Request, signed_in: bool) -> Response:
    return RedirectResponse(url="/")


def json_refusal(request: Request, signed_in: bool) -> Response:
    if signed_in:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)
    return JSONResponse({"error": "Non authentifié."}, status_code=401)


def admin_only(refusal: Callable[[Request, bool], Response]):
    def check(request: Request, session: SessionDep) -> None:
        user, roles = signed_in_user(request, session)
        if not user or not is_admin(roles):
            raise AccessRefused(refusal(request, bool(user)))

    return Depends(check)


def get_role_scopes(roles: list[str], name: str) -> list[str]:
    scopes: list[str] = []
    seen_scopes: set[str] = set()

    if not roles:
        return scopes

    for role in roles:
        if not isinstance(role, str) or role_name(role) != name:
            continue

        for scope in parse_role_scopes(role):
            if scope not in seen_scopes:
                seen_scopes.add(scope)
                scopes.append(scope)

    return scopes


def get_allowed_campuses(roles: list[str]) -> list[str]:
    return get_role_scopes(roles, "campus_manager")


def get_program_codes_for_campuses(
    session: Session, campuses: list[str]
) -> list[str]:
    if not campuses:
        return []

    return list(
        session.exec(
            select(Program.code)
            .where(Program.campus.in_(campuses))
            .order_by(Program.code)
        ).all()
    )


def get_campus_manager_program_codes(
    session: Session, roles: list[str]
) -> list[str]:
    return get_program_codes_for_campuses(session, get_allowed_campuses(roles))


def get_results_program_codes(
    session: Session, roles: list[str]
) -> list[str]:
    program_codes = get_role_scopes(roles, "program_manager")
    program_codes.extend(get_role_scopes(roles, "facilitator"))
    program_codes.extend(get_campus_manager_program_codes(session, roles))
    
    return list(dict.fromkeys(program_codes))


def can_manage_survey(roles: list[str], survey_program: str | None) -> bool:
    roles = roles or []
    return is_admin(roles) or survey_program in get_role_scopes(roles, "program_manager")


def can_duplicate_survey(roles: list[str], survey_program: str | None) -> bool:
    return can_manage_survey(roles, survey_program)


def role_to_dashboard_slug(roles: List[str]) -> str:
    role_names = {role_name(role) for role in roles}
    if "admin" in role_names:
        return "admin"
    if "campus_manager" in role_names:
        return "campus-manager"
    if "program_manager" in role_names:
        return "program-manager"
    if "facilitator" in role_names:
        return "facilitator"
    return "student"


def get_student_dashboard_redirect(roles: list[str]) -> str | None:
    role_names = {role_name(role) for role in roles}
    if "admin" in role_names:
        return None
    if "campus_manager" in role_names:
        return "/dashboard/campus-manager"
    if "program_manager" in role_names:
        return "/dashboard/program-manager"
    if "facilitator" in role_names:
        return "/dashboard/facilitator"
    return None


def check_survey_access_and_status(
    session: Session,
    survey_id: int,
    roles: list[str],
    allowed_programs: list[str],
):
    survey = session.exec(
        select(Survey).where(Survey.survey_id == survey_id)
    ).first()
    if not survey:
        return (
            None,
            {"error": "Survey introuvable.", "status_code": 409},
            None,
            None,
        )

    if not is_admin(roles) and survey.program not in allowed_programs:
        return (
            None,
            {
                "error": f"Formation '{survey.program}' non autorisée pour votre rôle.",
                "status_code": 403,
            },
            None,
            None,
        )

    respondents_count = (
        session.exec(
            select(func.count(Respondent.user_id)).where(
                Respondent.survey_id == survey_id,
            )
        ).first()
        or 0
    )
    answers_count = (
        session.exec(
            select(func.count(Respondent.user_id)).where(
                Respondent.survey_id == survey_id,
                Respondent.submission_date
                != None,
            )
        ).first()
        or 0
    )

    warning_msg = None

    return survey, warning_msg, respondents_count, answers_count
