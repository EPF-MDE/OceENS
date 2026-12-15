"""Administration des modeles de sondage."""

from typing import Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from oceens import survey_templates
from oceens.core.database import SessionDep
from oceens.core.dependencies import templates
from oceens.core.security import signed_in_user

api_router = APIRouter(tags=["API"], prefix="/api")
backend_router = APIRouter(tags=["Backend"], prefix="/backend")

# Comme ailleurs, chaque route commence par le même contrôle admin
# (signed_in_user, puis "admin" dans les rôles).

# Le statut et le texte de chaque refus du paquet survey_templates.
_REFUSALS = {
    "unknown_template": (404, "Template introuvable."),
    "template_active": (409, "Désactivez le template avant de le modifier."),
    "template_in_use": (
        409,
        "Ce template est utilisé par des sondages existants et ne peut pas être supprimé.",
    ),
}


def _refused(refusal: survey_templates.TemplateError) -> JSONResponse:
    status, message = _REFUSALS[refusal.reason]
    return JSONResponse({"error": message}, status_code=status)


# ┌─ Page : Gestion des templates (admin only) ─────────────────────────┐
@backend_router.get("/templates", response_class=HTMLResponse)
def backend_templates_page(request: Request, session: SessionDep):
    """Page d'admin listant les templates avec leurs sections/questions/sondages."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    return templates.TemplateResponse(
        request=request,
        name="backend/templates.html",
        context={
            "user": user,
            "templates_data": survey_templates.list_templates(session),
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )
# └────────────────────────────────────────────────────────────────────┘


# ┌─ API : CRUD Templates (admin only) ─────────────────────────────────┐
@api_router.post("/templates")
def create_template(
    request: Request,
    session: SessionDep,
    name: Optional[str] = Form(None),
):
    """Crée un nouveau template vide."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        template_id = survey_templates.save_template(session, name)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la création."}, status_code=500)

    return JSONResponse({"ok": True, "template_id": template_id})


@api_router.put("/templates/{template_id}")
def update_template(
    request: Request,
    template_id: int,
    session: SessionDep,
    name: Optional[str] = Form(None),
):
    """Renomme un template (interdit s'il est actif)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.save_template(session, name, template_id=template_id)
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la mise à jour."}, status_code=500)

    return JSONResponse({"ok": True})


@api_router.delete("/templates/{template_id}")
def delete_template(request: Request, template_id: int, session: SessionDep):
    """Supprime un template et sa hiérarchie, sauf s'il sert à des sondages (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        survey_templates.delete_template(session, template_id)
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la suppression."}, status_code=500)

    return JSONResponse({"ok": True})


@api_router.post("/templates/{template_id}/toggle-active")
def toggle_template_active(request: Request, template_id: int, session: SessionDep):
    """Bascule l'état actif/inactif d'un template.

    Activer un template le verrouille (plus modifiable) ; le désactiver le
    rend de nouveau éditable.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        active = survey_templates.toggle_template(session, template_id)
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la mise à jour."}, status_code=500)

    # 0 ou 1, comme en base, et non false ou true.
    return JSONResponse({"ok": True, "active": int(active)})


@api_router.post("/templates/{template_id}/duplicate")
def duplicate_template(request: Request, template_id: int, session: SessionDep):
    """Duplique un template en profondeur : sections → questions → options."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        copy_id = survey_templates.duplicate_template(session, template_id)
    except survey_templates.TemplateError as refusal:
        return _refused(refusal)
    except Exception:
        return JSONResponse({"error": "Erreur lors de la duplication."}, status_code=500)

    return JSONResponse({"ok": True, "template_id": copy_id})

# └────────────────────────────────────────────────────────────────────┘
