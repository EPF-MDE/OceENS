from typing import Optional

from sqlalchemy import Column, String
from sqlmodel import Field, SQLModel


class Setting(SQLModel, table=True):
    __tablename__ = "settings"

    key: Optional[str] = Field(
        default=None, sa_column=Column("key", String, primary_key=True)
    )

    value: Optional[str] = Field(default=None, sa_column=Column("value", String))

    description: Optional[str] = Field(
        default=None, sa_column=Column("description", String)
    )
