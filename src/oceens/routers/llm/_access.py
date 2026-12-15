from oceens.core.security import signed_in_user


def is_admin(request, session):
    user, roles = signed_in_user(request, session)
    return bool(user) and "admin" in roles
