"""Les filtres des dashboards : année, semestre et filière."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SurveyFilters:
    """Les filtres choisis à l'écran (valeur vide = pas de filtre sur ce champ)."""

    school_year: str | None = None
    semester: str | None = None
    program: str | None = None


def filter_surveys(surveys: list[dict], filters: SurveyFilters) -> list[dict]:
    """Garde les sondages qui répondent à tous les filtres renseignés."""
    return [
        s
        for s in surveys
        if (not filters.school_year or s["school_year"] == filters.school_year)
        and (not filters.semester or s["semester"] == filters.semester)
        and (not filters.program or s["program"] == filters.program)
    ]


def available_programs(surveys: list[dict]) -> list[dict]:
    """Les filières des sondages, sans doublon, triées par nom."""
    name_by_code = {s["program"]: s["program_name"] for s in surveys if s["program"]}
    return sorted(
        ({"code": code, "name": name} for code, name in name_by_code.items()),
        key=lambda p: p["name"],
    )
