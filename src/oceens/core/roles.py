def split_role(role: str) -> tuple[str, list[str]]:
    name, _, scopes = role.partition(":")
    return name, [scope.strip() for scope in scopes.split(";") if scope.strip()]


def role_name(role: str) -> str:
    return split_role(role)[0]


def parse_role_scopes(role: str) -> list[str]:
    return split_role(role)[1] if isinstance(role, str) else []


def is_admin(roles: list[str]) -> bool:
    return "admin" in roles
