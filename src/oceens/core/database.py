import logging
import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends
from sqlalchemy import text
from sqlmodel import SQLModel, create_engine, Session, select

from oceens.core.teacher_names import normalise_stored_teacher_names
from oceens.models import User

logger = logging.getLogger("uvicorn.error")

_CHECKOUT_ROOT = Path(__file__).resolve().parents[3]
PROJECT_ROOT = (
    _CHECKOUT_ROOT if (_CHECKOUT_ROOT / "pyproject.toml").exists() else Path.cwd()
)
DEFAULT_DATABASE_DIR = PROJECT_ROOT / "database"
RAW_DATABASE_PATH = os.getenv("LOCAL_DATABASE_DIR")

if RAW_DATABASE_PATH:
    DATABASE_PATH = Path(RAW_DATABASE_PATH).expanduser()
    if not DATABASE_PATH.is_absolute():
        DATABASE_PATH = (PROJECT_ROOT / DATABASE_PATH).resolve()
else:
    DATABASE_PATH = DEFAULT_DATABASE_DIR.resolve()

DATABASE_PATH.mkdir(parents=True, exist_ok=True)
DATABASE_URL = f"sqlite:///{(DATABASE_PATH / 'db_oceens.db').resolve().as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    pool_size=20,
    hide_parameters=True,
)

_ADDED_COLUMNS = {
    "summaries": (
        ("model_used", "TEXT"),
        ("input_tokens", "INTEGER"),
        ("output_tokens", "INTEGER"),
    ),
    "prompts": (("provider_id", "INTEGER"),),
    "llm_model_prices": (
        ("flat_cost_min", "REAL DEFAULT 0"),
        ("flat_cost_max", "REAL DEFAULT 0"),
    ),
}


def migrate_added_columns():
    with engine.connect() as connection:
        for table, columns in _ADDED_COLUMNS.items():
            exists = connection.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:t"),
                {"t": table},
            ).first()
            if not exists:
                continue

            present = {
                row[1]
                for row in connection.execute(text(f"PRAGMA table_info({table})"))
            }

            for column, sql_type in columns:
                if column in present:
                    continue
                connection.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
                )
                connection.commit()
                logger.info("Migration : colonne %s.%s ajoutée", table, column)


def create_db_and_tables():
    SQLModel.metadata.create_all(engine)
    migrate_added_columns()
    normalise_stored_teacher_names(engine)

def get_session() -> Session:
    with Session(engine) as session:
        yield session

SessionDep = Annotated[Session, Depends(get_session)]

def get_or_create_user(email: str) -> str:
    email = email.strip().lower()

    statement = select(User).where(User.mail == email)
    with Session(engine) as session:
        user = session.exec(statement).first()

        if not user:
            user = User(mail=email)
            session.add(user)
            session.commit()
            session.refresh(user)

        return user
