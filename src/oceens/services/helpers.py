"""Helpers metier partages : navigation, tri."""

import re
import unicodedata

from typing import Dict, Optional


DASHBOARD_NAVIGATION = (
    {
        "role": "facilitator",
        "slug": "facilitator",
        "label": "Animateur",
    },
    {
        "role": "program_manager",
        "slug": "program-manager",
        "label": "RP-RM",
    },
    {
        "role": "campus_manager",
        "slug": "campus-manager",
        "label": "Direction de campus",
    },
    {
        "role": "admin",
        "slug": "admin",
        "label": "Administrateur",
    },
    {
        "role": "student",
        "slug": "student",
        "label": "Étudiant",
    },
)


def get_dashboard_navigation(
    roles: list[str], current_dashboard: str
) -> list[dict[str, str]]:
    """Retourne les autres dashboards accessibles pour les rôles fournis."""
    role_names = {role.split(":", 1)[0] for role in roles}

    if "admin" in role_names:
        available_roles = {
            "facilitator",
            "program_manager",
            "admin",
            "student",
        }
        if "campus_manager" in role_names:
            available_roles.add("campus_manager")
    else:
        available_roles = role_names & {
            "facilitator",
            "program_manager",
            "campus_manager",
        }

    return [
        {
            "url": f"/dashboard/{dashboard['slug']}",
            "label": dashboard["label"],
        }
        for dashboard in DASHBOARD_NAVIGATION
        if dashboard["role"] in available_roles
        and dashboard["slug"] != current_dashboard
    ]


def parse_name(full_name: Optional[str], fallback_id: int) -> Dict[str, Optional[str]]:
    """Découpe un nom complet en prénom / nom.

    Le premier mot est le prénom, le reste le nom. Renvoie un dict avec un id
    de repli si le nom est vide.
    """
    if not full_name:
        return {"id": fallback_id, "firstname": None, "name": None}
    parts = full_name.strip().split()
    if len(parts) == 1:
        return {"id": fallback_id, "firstname": parts[0], "name": ""}
    return {"id": fallback_id, "firstname": parts[0], "name": " ".join(parts[1:])}


def teacher_sort_key(name: str) -> str:
    """Clé de tri d'un nom d'enseignant, insensible à la casse et aux accents.

    Normalise en retirant les accents (NFD + suppression des diacritiques) et
    en compactant les espaces, pour trier "Éric" et "eric" au même endroit.
    """
    normalized = unicodedata.normalize("NFD", name.casefold())
    without_accents = "".join(
        char for char in normalized if unicodedata.category(char) != "Mn"
    )
    return re.sub(r"\s+", " ", without_accents).strip()


# ┌─ Gestion du cycle de vie (lifespan) ──────────────────────────────────┐
