import logging

from sqlalchemy import Engine, text

from oceens.core.mojibake import clean_mojibake, looks_damaged

logger = logging.getLogger("uvicorn.error")

_TABLES = ("modules", "answers", "summaries")


def stored_teacher_name(name: str | None) -> str | None:
    while name and name != name.title():
        name = name.title()
    return name


def repaired_teacher_name(name: str | None) -> str | None:
    if not name:
        return name
    repaired = clean_mojibake(name)
    return name if looks_damaged(repaired) else stored_teacher_name(repaired)


def normalise_stored_teacher_names(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.connection.driver_connection.create_function(
            "repaired_teacher_name", 1, repaired_teacher_name, deterministic=True
        )
        for table in _TABLES:
            updated = connection.execute(text(
                f"UPDATE {table} SET teacher = repaired_teacher_name(teacher)"
                " WHERE teacher <> repaired_teacher_name(teacher)"
            ))
            if updated.rowcount:
                logger.info(
                    "Migration : noms d'enseignants de %s, %s ligne(s) réécrite(s)", table, updated.rowcount
                )
