"""Pages HTML : accueil et dashboards par role."""

import re

from typing import List, Optional
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import func, select
from oceens.core.database import SessionDep
from oceens.dashboards import SurveyBoard, SurveyFilters, student_surveys, survey_board, teacher_satisfaction
from oceens.models import Module, Program, Role, Survey, Template, User
from oceens.core.dependencies import templates
from oceens.core.security import VALID_ROLES, can_duplicate_survey, check_role, get_allowed_campuses, get_campus_manager_program_codes, get_results_program_codes, get_student_dashboard_redirect, get_role_scopes, parse_role_scopes, require_roles, role_to_dashboard_slug, signed_in_user
from oceens.services.helpers import build_survey_prefill, get_dashboard_navigation, teacher_sort_key

router = APIRouter(tags=["Pages"])
dashboard_router = APIRouter(tags=["Dashboard"], prefix="/dashboard")


# ┌─ Route : Page d'accueil (version app.py conservée) ──────────────┐
@router.get("/", response_class=HTMLResponse)
async def index(request: Request, session: SessionDep):
    """
    Page d'accueil. Si l'utilisateur est déjà connecté avec un rôle
    valide, redirection vers son dashboard. Sinon, affichage du login.
    """
    user, roles = signed_in_user(request, session)
    if user:
        slug = role_to_dashboard_slug(roles)
        dashboard_url = f"/dashboard/{slug}"
        survey_error = request.session.pop("survey_redirect_error", None)
        survey_error_query = {
            "access_denied": "survey_access",
            "not_found": "survey_not_found",
        }.get(survey_error)
        if survey_error_query:
            dashboard_url += f"?error={survey_error_query}"
        return RedirectResponse(url=dashboard_url)
    return templates.TemplateResponse(request=request, name="index.html")

# └────────────────────────────────────────────────────────────────┘
 

# ┌─ Route : Paramétrage (accès restreint Admin + RP-RM) ──────────────┐
@dashboard_router.get("/survey-create", response_class=HTMLResponse)
def surveys_create(
    request: Request,
    session: SessionDep,
    duplicate_from: Optional[int] = None,
):
    """Page de création/paramétrage d'un sondage (admin, RP).

    Le paramètre optionnel `duplicate_from` pré-remplit le formulaire à partir
    d'un sondage existant (fonction de duplication).
    """
    # ── Sécurité : vérifier que l'utilisateur est Admin ou RP-RM ──
    user,roles = require_roles(request, session, ["admin", "program_manager"])
    if user is None:
        # Utilisateur non connecté ou rôle insuffisant → redirection
        return RedirectResponse(url="/")

    # Déterminer les formations autorisées pour un RP-RM
    allowed_programs = get_role_scopes(roles, "program_manager")

    survey_prefill = None
    if duplicate_from is not None:
        # La duplication est réservée aux RP-RM, même si la page de
        # création classique reste aussi accessible aux admins.
        if not check_role(roles, ["program_manager","admin"]):
            return HTMLResponse(content="Accès refusé.", status_code=403)

        source_survey = session.exec(
            select(Survey).where(Survey.survey_id == duplicate_from)
        ).first()
        if source_survey is None:
            return HTMLResponse(content="Sondage source introuvable.", status_code=409)

        if not can_duplicate_survey(roles, source_survey.program):
            return HTMLResponse(content="Accès refusé.", status_code=403)

        source_modules = session.exec(
            select(Module)
            .where(Module.survey_id == source_survey.survey_id)
            .order_by(Module.module_id)
        ).all()
        survey_prefill = build_survey_prefill(source_survey, source_modules)

    # Admin pur (sans rôle program_manager) voit tous les templates,
    # les autres (rprm seul ou rprm+admin) ne voient que les actifs
    is_pure_admin = "admin" in roles and not any(
        r.startswith("program_manager") for r in roles
    )
    if is_pure_admin:
        survey_templates = session.exec(select(Template).order_by(Template.template_id)).all()
    else:
        survey_templates = session.exec(
            select(Template).where(Template.active == True).order_by(Template.template_id)
        ).all()

    # Extract all distinct school years
    school_years = session.exec(select(Survey.school_year).distinct()).all()

    # Extract all distinct teachers, scopés au périmètre du RPRM : un
    # admin (sans périmètre RPRM) voit tous les profs, un RPRM ne voit
    # que ceux déjà associés à des modules de ses formations.
    is_unrestricted_admin = (
        allowed_programs is None or allowed_programs == []
    ) and "admin" in roles
    # teacher_query = select(Module.teacher).distinct()
    # if not is_unrestricted_admin:
    #     teacher_query = teacher_query.join(
    #         Survey, Survey.survey_id == Module.survey_id
    #     ).where(Survey.program.in_(allowed_programs))
    # associated_teachers = session.exec(teacher_query).all()
    associated_teachers = session.exec(select(Module.teacher).distinct()).all()

    teachers = set()
    for at in associated_teachers:
        if not at:
            continue
        for teacher in at.split(","):
            teacher = teacher.strip().title()
            if teacher:
                teachers.add(teacher)

    if is_unrestricted_admin:
        programs_list = session.exec(select(Program)).all()
    else:
        programs_list = session.exec(
            select(Program).where(Program.code.in_(allowed_programs))
        ).all()

    campus = {}
    for program in programs_list:
        campus[program.code] = program.campus

    return templates.TemplateResponse(
        request=request,
        name="dashboard/survey_create.html",
        context={
            "request": request,
            "survey_templates": survey_templates,
            "campus": campus,
            "programs": programs_list,
            "school_years": school_years,
            "teachers_list": sorted(teachers, key=teacher_sort_key),
            "survey_prefill": survey_prefill,
            "user": user,
        },
    )

# └────────────────────────────────────────────────────────────────┘


@dashboard_router.get("/student", response_class=HTMLResponse)
async def student_dashboard(request: Request, session: SessionDep):
    """Dashboard étudiant : liste des sondages auxquels il est convié."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    dashboard_redirect = get_student_dashboard_redirect(roles)
    if dashboard_redirect:
        return RedirectResponse(url=dashboard_redirect)

    board = student_surveys(session, user["email"])
    context = {
        "user": user,
        "surveys": board.surveys,
        "all_answered_or_closed": board.all_answered_or_closed,
        "dashboard_navigation": get_dashboard_navigation(roles, "student"),
    }
    return templates.TemplateResponse(
        request=request,
        name="dashboard/student.html",
        context=context,
    )


def _board_context(user: dict, board: SurveyBoard, filters: SurveyFilters) -> dict:
    """La part du contexte commune aux quatre dashboards de sondages."""
    return {
        "user": user,
        "surveys": board.surveys,
        "stats_by_survey": board.stats_by_survey,
        "avg_stats": board.avg_stats,
        "available_school_years": board.available_school_years,
        "available_programs": board.available_programs,
        "selected_school_year": filters.school_year or "",
        "selected_semester": filters.semester or "",
        "selected_program": filters.program or "",
    }


@dashboard_router.get("/program-manager", response_class=HTMLResponse)
async def program_manager_dashboard(
    request: Request,
    session: SessionDep,
    school_year: Optional[str] = None,
    semester: Optional[str] = None,
    program: Optional[str] = None,
):
    """Dashboard responsable de programme : sondages de ses filières.

    Les paramètres optionnels (année, semestre, filière) filtrent la liste
    affichée, dans la limite du périmètre de l'utilisateur.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if not check_role(roles, ["program_manager", "admin"]):
        return RedirectResponse(url="/")

    allowed_programs = get_role_scopes(roles, "program_manager")
    filters = SurveyFilters(school_year, semester, program)
    board = survey_board(session, allowed_programs, filters)

    context = {
        **_board_context(user, board, filters),
        "programs": board.programs,
        "allowed_programs":allowed_programs,
        "can_view_survey_students": True,
        "can_delete_survey": True,
        "can_update_survey_status": True,
        "can_duplicate_survey": True,
        "can_generate_summaries":True,
        "prompts": board.prompts,
        "summaries": board.summaries,
        "dashboard_navigation": get_dashboard_navigation(
            roles, "program-manager"
        ),
    }

    return templates.TemplateResponse(
        request=request,
        name="dashboard/program_manager.html",
        context=context,
    )


@dashboard_router.get("/campus-manager", response_class=HTMLResponse)
async def campus_manager_dashboard(
    request: Request,
    session: SessionDep,
    school_year: Optional[str] = None,
    semester: Optional[str] = None,
    program: Optional[str] = None,
):
    """Dashboard direction de campus : sondages fermés avec répondants.

    Ce rôle consulte les résultats à l'échelle du campus sans diffuser les
    sondages (lien questionnaire et QR code masqués côté template).
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if not check_role(roles, ["campus_manager"]):
        return RedirectResponse(url="/")

    allowed_campuses = get_allowed_campuses(roles)
    program_codes = get_campus_manager_program_codes(session, roles)
    filters = SurveyFilters(school_year, semester, program)
    board = survey_board(session, program_codes, filters, results_only=True)

    context = {
        **_board_context(user, board, filters),
        "allowed_campuses": allowed_campuses,
        "can_view_survey_students": False,
        "can_delete_survey": False,
        "can_update_survey_status": False,
        "can_duplicate_survey": False,
        "can_generate_summaries": False,
        "can_view_visualisation": True,
        "can_export_survey": True,
        "can_view_survey_link": False,
        "dashboard_navigation": get_dashboard_navigation(
            roles, "campus-manager"
        ),
    }

    return templates.TemplateResponse(
        request=request,
        name="dashboard/campus_manager.html",
        context=context,
    )


@dashboard_router.get("/teachers/analytics", response_class=HTMLResponse)
async def teachers_analytics(
    request: Request,
    session: SessionDep,
    school_year: Optional[str] = None,
    semester: Optional[str] = None,
    program: Optional[str] = None,
    teacher: Optional[str] = None,
):
    """Score de satisfaction agrégé par enseignant (campus_manager, RP).

    Filtrable par année, semestre, filière et enseignant, dans le périmètre
    du rôle de l'utilisateur.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if not check_role(roles, ["campus_manager", "program_manager"]):
        return RedirectResponse(url="/")

    # Scope : union des programmes accessibles selon les rôles de l'utilisateur
    # (campus_manager → programmes du campus, program_manager → programmes assignés).
    program_codes = get_results_program_codes(session, roles)
    filters = SurveyFilters(school_year, semester, program)
    board = teacher_satisfaction(session, program_codes, filters, teacher)

    context = {
        "user": user,
        "teachers": board.teachers,
        "available_school_years": board.available_school_years,
        "available_programs": board.available_programs,
        "available_teachers": board.available_teachers,
        "selected_school_year": school_year or "",
        "selected_semester": semester or "",
        "selected_program": program or "",
        "selected_teacher": teacher or "",
        "dashboard_navigation": get_dashboard_navigation(roles, ""),
    }

    return templates.TemplateResponse(
        request=request,
        name="dashboard/teachers-analytics.html",
        context=context,
    )


@dashboard_router.get("/facilitator", response_class=HTMLResponse)
async def facilitator_dashboard(
    request: Request,
    session: SessionDep,
    school_year: Optional[str] = None,
    semester: Optional[str] = None,
    program: Optional[str] = None,
):
    """Dashboard animateur : sondages des filières qu'il anime (filtrable)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if not check_role(roles, ["facilitator", "admin"]):
        return RedirectResponse(url="/")

    allowed_programs = get_role_scopes(roles, "facilitator")
    filters = SurveyFilters(school_year, semester, program)
    board = survey_board(session, allowed_programs, filters)

    context = {
        **_board_context(user, board, filters),
        "programs": board.programs,
        "allowed_programs":allowed_programs,
        "can_view_survey_students": True,
        "can_delete_survey": False,
        "can_update_survey_status": True,
        "can_duplicate_survey": False,
        "can_generate_summaries":True,
        "prompts": board.prompts,
        "summaries": board.summaries,
        "dashboard_navigation": get_dashboard_navigation(roles, "facilitator"),
    }

    return templates.TemplateResponse(
        request=request,
        name="dashboard/facilitator.html",
        context=context,
    )

def extract_name(email):
    """Déduit un nom affichable depuis un mail : "jean.dupont@x" → "Jean Dupont"."""
    local_part = email.split("@")[0]
    return " ".join(local_part.split(".")).title()

def extract_initials(email):
    """Déduit les initiales depuis un mail : "jean.dupont@x" → "JD"."""
    local_part = email.split("@")[0]

    # (?:^|[.\-\@]) -> Groupe non capturant : début de chaîne OU un séparateur
    # ([a-zA-Z])    -> Groupe capturant : la première lettre qui suit
    pattern = r"(?:^|[.\-\@])([a-zA-Z])"

    # Récupérer toutes les premières lettres, les concaténer en majuscules
    matches = re.findall(pattern, local_part)
    return "".join(matches).upper()


@dashboard_router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    session: SessionDep,
    school_year: Optional[str] = None,
    semester: Optional[str] = None,
    program: Optional[str] = None,
):
    """Dashboard administrateur : vue globale de tous les sondages (filtrable)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if not ("admin" in roles):
        return RedirectResponse(url="/")

    filters = SurveyFilters(school_year, semester, program)
    board = survey_board(session, None, filters)

    db_users = session.exec(
        select(User, func.group_concat(Role.role))
        .join(Role, Role.user_id == User.user_id, isouter=True)
        .group_by(User.user_id)
    ).all()
    users = [
        {
            "user_id": u[0].user_id,
            "mail": u[0].mail,
            "roles": u[1].split(",") if u[1] else ["student"],
            "initials": extract_initials(u[0].mail),
            "name": extract_name(u[0].mail),
        }
        for u in db_users
    ]

    context = {
        **_board_context(user, board, filters),
        "programs": board.programs,
        "campuses": board.campuses,
        "users": users,
        "can_view_survey_students": True,
        "can_delete_survey": True,
        "can_update_survey_status": True,
        "can_duplicate_survey": True,
        "can_generate_summaries":True,
        "prompts": board.prompts,
        "summaries": board.summaries,
        "dashboard_navigation": get_dashboard_navigation(roles, "admin"),
    }
    return templates.TemplateResponse(
        request=request,
        name="dashboard/admin.html",
        context=context,
    )

# └────────────────────────────────────────────────────────────────┘

# ┌─ API : Gestion des rôles utilisateurs (accès restreint Admin) ────┐
