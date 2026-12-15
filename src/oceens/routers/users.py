from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from oceens import accounts
from oceens.accounts import AccountError
from oceens.core.database import SessionDep
from oceens.core.security import require_roles
from typing import List

router = APIRouter(tags=["API"], prefix="/api")


class RoleUpdate(BaseModel):
    roles: List[str]


class UserCreate(BaseModel):
    email: str


@router.post("/users")
def create_user(request: Request, body: UserCreate, session: SessionDep):
    """Crée un utilisateur à partir d'un mail, avec le rôle 'student' par défaut.

    Réservé aux admins. Valide le format du mail et son domaine (mêmes règles
    que l'inscription des étudiants), refuse les doublons.
    """
    user,roles = require_roles(request, session, ["admin"])
    if user is None:
        return JSONResponse(
            content={"error": "Accès refusé. Rôle Admin requis."}, status_code=403
        )

    try:
        user = accounts.create_user(session, body.email)
    except AccountError as refusal:
        if refusal.reason == "user_exists":
            return JSONResponse(
                content={"error": "Cet utilisateur existe déjà."}, status_code=409
            )
        return JSONResponse(
            content={"error": "Adresse e-mail invalide ou domaine non autorisé."},
            status_code=422,
        )
    except Exception:
        return JSONResponse(
            content={"error": "Impossible de créer cet utilisateur."}, status_code=500
        )

    return {"user_id": user.user_id, "mail": user.mail, "roles": ["student"]}


@router.put("/users/{user_id}/role")
def update_user_role(
    request: Request, user_id: int, body: RoleUpdate, session: SessionDep
):
    """Remplace l'ensemble des rôles d'un utilisateur (admin uniquement)."""
    admin,roles = require_roles(request, session, ["admin"])
    if admin is None:
        return JSONResponse(
            content={"error": "Accès refusé. Rôle Admin requis."},
            status_code=403,
        )

    try:
        user = accounts.replace_roles(session, user_id, body.roles)
    except AccountError as refusal:
        if refusal.reason == "unknown_user":
            return JSONResponse(
                content={"detail": f"Utilisateur {user_id} introuvable"},
                status_code=409,
            )
        return JSONResponse(
            content={"detail": f"Rôle invalide : '{refusal.role}'"},
            status_code=422,
        )

    return {"user_id": user.user_id, "mail": user.mail, "roles": body.roles}
