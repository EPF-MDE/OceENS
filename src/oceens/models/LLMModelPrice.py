from typing import Optional

from sqlalchemy import Column, Float, ForeignKey, Integer, String
from sqlmodel import Field, SQLModel


class LLMModelPrice(SQLModel, table=True):
    __tablename__ = "llm_model_prices"

    price_id: Optional[int] = Field(
        default=None,
        sa_column=Column("price_id", Integer, primary_key=True, autoincrement=True),
    )

    provider_id: Optional[int] = Field(
        default=None,
        sa_column=Column(
            "provider_id",
            Integer,
            ForeignKey("llm_providers.provider_id"),
            nullable=True,
        ),
    )

    model: Optional[str] = Field(sa_column=Column("model", String, nullable=False))

    flat_cost_min: float = Field(
        default=0.0,
        sa_column=Column("flat_cost_min", Float, nullable=False, default=0.0),
    )

    flat_cost_max: float = Field(
        default=0.0,
        sa_column=Column("flat_cost_max", Float, nullable=False, default=0.0),
    )

    input_price_per_mtok: float = Field(
        default=0.0,
        sa_column=Column("input_price_per_mtok", Float, nullable=False, default=0.0),
    )

    output_price_per_mtok: float = Field(
        default=0.0,
        sa_column=Column("output_price_per_mtok", Float, nullable=False, default=0.0),
    )

    note: Optional[str] = Field(default=None, sa_column=Column("note", String))
