"""Les utilisateurs et leurs rôles."""

import re

from sqlmodel import Session, delete, func, select

from oceens.accounts._email import clean_email
from oceens.accounts._errors import AccountError
from oceens.core.security import VALID_ROLES, check_role, parse_role_scopes
from oceens.models import Program, Role, User


def list_users(session: Session) -> list[dict]:
    """Tous les utilisateurs, avec leurs rôles ; sans rôle, on est étudiant."""
    rows = session.exec(
        select(User, func.group_concat(Role.role))
        .join(Role, Role.user_id == User.user_id, isouter=True)
        .group_by(User.user_id)
    ).all()
    return [
        {
            "user_id": user.user_id,
            "mail": user.mail,
            "roles": roles.split(",") if roles else ["student"],
            "initials": _extract_initials(user.mail),
            "name": _extract_name(user.mail),
        }
        for user, roles in rows
    ]


def create_user(session: Session, email: str) -> User:
    """Crée un utilisateur, avec le rôle "student".

    Refuse un mail invalide ("invalid_email") ou déjà pris ("user_exists").
    """
    email = clean_email(email)
    if session.exec(select(User).where(func.lower(User.mail) == email)).first():
        raise AccountError("user_exists")

    try:
        user = User(mail=email)
        session.add(user)
        session.flush()  # pour obtenir l'user_id généré
        session.add(Role(user_id=user.user_id, role="student"))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return user


def replace_roles(session: Session, user_id: int, roles: list[str]) -> User:
    """Remplace tous les rôles d'un utilisateur par `roles`.

    Refuse un rôle inconnu ou au campus inexistant ("invalid_role"), puis un
    utilisateur inconnu ("unknown_user"). L'ancienne liste est supprimée et
    validée d'abord : si la nouvelle échoue, l'utilisateur reste sans rôle.
    """
    campuses = set(session.exec(select(Program.campus).distinct()).all())
    for role in roles:
        if not check_role([role], list(VALID_ROLES)) or not _has_valid_campuses(role, campuses):
            raise AccountError("invalid_role", role)
    user = session.get(User, user_id)
    if not user:
        raise AccountError("unknown_user")

    try:
        session.exec(delete(Role).where(Role.user_id == user_id))
        session.commit()
        session.add_all([Role(user_id=user_id, role=role) for role in roles])
        session.commit()
    except Exception:
        session.rollback()
        raise
    return user


def _has_valid_campuses(role: str, campuses: set[str]) -> bool:
    """Un campus_manager a au moins un campus, et tous existent.

    Les autres rôles n'ont pas de campus à contrôler.
    """
    if role.split(":", 1)[0] != "campus_manager":
        return True
    role_campuses = parse_role_scopes(role)
    return bool(role_campuses) and set(role_campuses) <= campuses


def _extract_name(email: str) -> str:
    """Déduit un nom affichable depuis un mail : "jean.dupont@x" → "Jean Dupont"."""
    return email.split("@")[0].replace(".", " ").title()


def _extract_initials(email: str) -> str:
    """Déduit les initiales depuis un mail : "jean.dupont@x" → "JD"."""
    # La première lettre du mail, et celle qui suit chaque point ou tiret
    return "".join(re.findall(r"(?:^|[.\-])([a-zA-Z])", email.split("@")[0])).upper()
