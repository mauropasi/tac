"""Physical source models (tables, custom SQL, joins, and unions)."""

from __future__ import annotations

from typing import Any, List, Literal, Optional
from ..base import (
    StrictModel,
    ComparisonOperator,
    Field,
    AliasChoices,
    model_validator,
)


class Model(StrictModel):
    """Pure physical building block (`source_table`, `custom_sql`, `*_join`, or `union`)."""

    type: Literal[
        "source_table",
        "custom_sql",
        "inner_join",
        "left_join",
        "right_join",
        "full_join",
        "union",
    ] = Field(
        "source_table",
        description="Physical model type: source_table | custom_sql | inner_join | left_join | right_join | full_join | union",
    )
    connection: Optional[str] = Field(
        None,
        description="Connection slug in `connections:` (optional when only 1 connection exists)",
    )
    table_name: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("table_name", "table"),
        description="Remote database table name (for type='source_table')",
    )
    schema_name: Optional[str] = Field(
        None,
        alias="schema",
        validation_alias=AliasChoices("schema", "schema_name"),
        description="Remote database schema (for type='source_table')",
    )
    query: Optional[str] = Field(
        None, description="Custom SQL query text (for type='custom_sql')"
    )
    left: Optional[str] = Field(
        None, description="Left model slug (for *_join types)"
    )
    right: Optional[str] = Field(
        None, description="Right model slug (for *_join types)"
    )
    using: Optional[str] = Field(
        None, description="Shorthand column slug when both sides join on the same column"
    )
    on_left: Optional[str] = Field(None, description="Left join column or expression")
    operator: ComparisonOperator = ComparisonOperator.EQ
    on_right: Optional[str] = Field(None, description="Right join column or expression")
    models: List[str] = Field(
        default_factory=list, description="Model slugs to union (for type='union')"
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_model_shorthands(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            if "table" in data and "table_name" not in data:
                data["table_name"] = data.pop("table")
            if data.get("using"):
                u = data["using"]
                data.setdefault("on_left", u)
                data.setdefault("on_right", u)
        return data

    @model_validator(mode="after")
    def validate_model_source(self) -> Model:
        if self.type == "source_table" and not self.table_name:
            raise ValueError("Model with type='source_table' requires 'table_name' (or 'table').")
        elif self.type == "custom_sql" and not self.query:
            raise ValueError("Model with type='custom_sql' requires 'query'.")
        elif self.type in ("inner_join", "left_join", "right_join", "full_join"):
            if not self.left or not self.right:
                raise ValueError(f"Model with type='{self.type}' requires 'left' and 'right' model slugs.")
        elif self.type == "union" and not self.models:
            raise ValueError("Model with type='union' requires 'models' list of model slugs.")
        return self
