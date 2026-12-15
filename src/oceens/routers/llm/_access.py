"""Contrôle d'accès partagé par les écrans d'administration LLM.

Les trois routeurs du paquet appliquent exactement la même règle : être
connecté et porter le rôle `admin`. La factoriser ici évite d'en avoir trois
copies qui divergent — le jour où la règle change, il n'y a qu'un endroit à
modifier, et pas d'écran oublié.
"""

from oceens.core.security import signed_in_user


def is_admin(request, session):
    """Vrai si la requête émane d'un administrateur authentifié."""
    user, roles = signed_in_user(request, session)
    return bool(user) and "admin" in roles
