"""Administration des sections et des questions."""

from typing import Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse
from oceens import survey_templates
from oceens.core.database import SessionDep
from oceens.core.security import signed_in_user

router = APIRouter(tags=["API"], prefix="/api")

# Chaque route commence par le même contrôle admin (signed_in_user, puis
# "admin" dans les rôles).

# Le statut et le texte de chaque refus du paquet survey_templates. Celui de
# "already_answered" dépend de la route.
_REFUSALS = {
    "unknown_template": (404, "Template introuvable."),
    "unknown_section": (404, "Section introuvable."),
    "unknown_question": (404, "Question introuvable."),
    "template_active": (409, "Désactivez le template avant de le modifier."),
}


def _refused(refusal: survey_templates.TemplateError, already_answered: str = "") -> JSONResponse:
    status, message = _REFUSALS.get(refusal.reason, (409, already_answered))
    return JSONResponse({"error": message}, status_code=status)


# ┌─ API : CRUD Sections (admin only) ──────────────────────────────────┐
@router.post("/sections")
def create_section(
    request: Request,
    session: SessionDep,
    template_id: int = Form(...),
    name: Optional[str] = Form(None),
    order: int = Form(0),
    section_type: Optional[str] = Form(None),
):
    """Crée une section dans un template (qui doit être inactif)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        section_id = survey_templates.save_section(
            session,
            template_id=template_id,
            name=name,
            order=order,
            section_type=section_type,
        )
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la création."}, status_code=500)

    return JSONResponse({"ok": True, "section_id": section_id})


@router.put("/sections/{section_id}")
def update_section(
    request: Request,
    section_id: int,
    session: SessionDep,
    name: Optional[str] = Form(None),
    order: int = Form(0),
    section_type: Optional[str] = Form(None),
):
    """Met à jour une section (template parent devant être inactif)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.save_section(
            session,
            edited_id=section_id,
            name=name,
            order=order,
            section_type=section_type,
        )
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la mise à jour."}, status_code=500)

    return JSONResponse({"ok": True})


@router.delete("/sections/{section_id}")
def delete_section(request: Request, section_id: int, session: SessionDep):
    """Supprime une section, sauf si ses questions ont déjà des réponses (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.delete_section(session, section_id)
    except survey_templates.TemplateError as refusal:
        return _refused(
            refusal, "Cette section contient des questions ayant des réponses existantes."
        )
    except Exception:
        return JSONResponse({"error": "Erreur lors de la suppression."}, status_code=500)

    return JSONResponse({"ok": True})
# └────────────────────────────────────────────────────────────────────┘


# ┌─ API : CRUD Questions (admin only) ─────────────────────────────────┐
@router.post("/questions")
def create_question(
    request: Request,
    session: SessionDep,
    section_id: int = Form(...),
    question_type: Optional[str] = Form(None),
    language: Optional[str] = Form(None),
    text_fr: Optional[str] = Form(None),
    text_en: Optional[str] = Form(None),
    is_optional: int = Form(0),
):
    """Crée une question dans une section (template parent devant être inactif)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        question_id = survey_templates.save_question(
            session,
            section_id=section_id,
            question_type=question_type,
            language=language,
            text_fr=text_fr,
            text_en=text_en,
            is_optional=bool(is_optional),
        )
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la création."}, status_code=500)

    return JSONResponse({"ok": True, "question_id": question_id})


@router.put("/questions/{question_id}")
def update_question(
    request: Request,
    question_id: int,
    session: SessionDep,
    question_type: Optional[str] = Form(None),
    language: Optional[str] = Form(None),
    text_fr: Optional[str] = Form(None),
    text_en: Optional[str] = Form(None),
    is_optional: int = Form(0),
):
    """Met à jour une question, sauf si elle a déjà des réponses (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.save_question(
            session,
            edited_id=question_id,
            question_type=question_type,
            language=language,
            text_fr=text_fr,
            text_en=text_en,
            is_optional=bool(is_optional),
        )
    except survey_templates.TemplateError as refusal:
        return _refused(
            refusal, "Cette question a des réponses existantes et ne peut pas être modifiée."
        )
    except Exception:
        return JSONResponse({"error": "Erreur lors de la mise à jour."}, status_code=500)

    return JSONResponse({"ok": True})


@router.delete("/questions/{question_id}")
def delete_question(request: Request, question_id: int, session: SessionDep):
    """Supprime une question, sauf si elle a déjà des réponses (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.delete_question(session, question_id)
    except survey_templates.TemplateError as refusal:
        return _refused(
            refusal, "Cette question a des réponses existantes et ne peut pas être supprimée."
        )
    except Exception:
        return JSONResponse({"error": "Erreur lors de la suppression."}, status_code=500)

    return JSONResponse({"ok": True})
# └────────────────────────────────────────────────────────────────────┘
