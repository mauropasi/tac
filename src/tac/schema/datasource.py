"""Tableau Data Source DSL Schema (.tds / .tdsx)."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union
from .base import (
    StrictModel,
    ConfigDict,
    Cardinality,
    ReferentialIntegrity,
    Field,
    AliasChoices,
    field_validator,
    model_validator,
)
from .calculations import (
    Column,
    Calculation,
    Parameter,
    Hierarchy,
    Set,
    Group,
    FilterItem,
    CategoricalFilter,
)


class ConnectionConfig(StrictModel):
    """Database connection specifications."""

    type: str = Field(
        ..., description="Database class: snowflake, postgres, bigquery, etc."
    )
    server: Optional[str] = Field(None, description="Host server address")
    port: Optional[int] = Field(None, description="Connection port")
    database: Optional[str] = Field(None, description="Target database name")
    schema_name: Optional[str] = Field(
        None, alias="schema", description="Target database schema"
    )
    warehouse: Optional[str] = Field(
        None, description="Compute warehouse (Snowflake)"
    )
    username: Optional[str] = Field(None, description="Service username")
    initial_sql: Optional[str] = Field(
        None, description="Session initialization SQL"
    )
    custom_attributes: Dict[str, Any] = Field(
        default_factory=dict, description="Vendor connection parameters"
    )


class ExtractRefreshConfig(StrictModel):
    """Hyper extract refresh mechanics."""

    type: Literal["full", "incremental"] = Field(
        "full", description="Refresh strategy"
    )
    increment_key: Optional[str] = Field(
        None, description="Field slug used for incremental delta tracking"
    )


class ExtractConfig(StrictModel):
    """Tableau Hyper extract settings."""

    model_config = ConfigDict(extra="allow")

    enabled: bool = Field(True, description="Enable extract mode vs live query")
    refresh: Optional[ExtractRefreshConfig] = None
    aggregate_visible: Optional[bool] = Field(
        False, description="Aggregate dimensions to visible levels in views"
    )


class PhysicalTable(StrictModel):
    """Physical database table binding."""

    type: Literal["table"] = "table"
    table_name: str = Field(..., description="Remote database table name")
    schema_name: Optional[str] = Field(
        None, alias="schema", description="Remote database schema"
    )


class CustomSQL(StrictModel):
    """Custom SQL query relation."""

    type: Literal["custom_sql"] = "custom_sql"
    query: str = Field(
        ..., description="SQL query text (may reference <[Parameters].[slug]>)"
    )


class PhysicalJoin(StrictModel):
    """Physical SQL join inside a logical table."""

    type: Literal["join"] = "join"
    join_type: Literal["inner", "left", "right", "full"] = "inner"
    left: Union[PhysicalTable, CustomSQL]
    right: Union[PhysicalTable, CustomSQL]
    on_left: str = Field(..., description="Left field reference")
    operator: Literal["=", "!=", "<", ">", "<=", ">="] = "="
    on_right: str = Field(..., description="Right field reference")


class LogicalTable(StrictModel):
    """Logical table container in the Tableau 2020.2+ data model."""

    label: Optional[str] = Field(
        None, description="Human display label in data pane"
    )
    physical_structure: Union[PhysicalTable, CustomSQL, PhysicalJoin] = Field(
        ..., description="Underlying physical relation"
    )


class Relationship(StrictModel):
    """Contextual relationship ('noodle') between two logical tables."""

    left_table: str = Field(..., description="Slug of left logical table")
    right_table: str = Field(..., description="Slug of right logical table")
    on_left: str = Field(..., description="Left table join field")
    operator: Literal["=", "!=", "<", ">", "<=", ">="] = "="
    on_right: str = Field(..., description="Right table join field")
    cardinality: Cardinality = Cardinality.MANY_TO_ONE
    referential_integrity: ReferentialIntegrity = ReferentialIntegrity.SOME

    @field_validator("cardinality", mode="before")
    def normalize_cardinality(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.replace("-", "_").lower()
        return v


class DataModel(StrictModel):
    """Overall data topology."""

    tables: Dict[str, LogicalTable] = Field(
        default_factory=dict, description="Logical tables keyed by slug"
    )
    relationships: List[Relationship] = Field(
        default_factory=list, description="Logical relationship noodles"
    )


class DataSource(StrictModel):
    """Root Tableau Data Source Specification (.tds / .tdsx)."""

    name: str = Field(..., description="Published data source name")
    id: Optional[str] = Field(None, description="Underlying XML name or connection identifier")
    version: Optional[str] = Field("1.0", description="Schema version indicator")
    label: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("label", "caption"),
        description="Human display caption for data source",
    )
    description: Optional[str] = Field(None, description="Documentation description")
    date_options: Optional[Dict[str, Any]] = Field(None, description="Fiscal year and week start settings")
    connection: Optional[ConnectionConfig] = None
    extract: Optional[Union[ExtractConfig, Dict[str, Any]]] = None
    model: Optional[DataModel] = None

    folders: List[str] = Field(
        default_factory=list,
        description="Optional prioritized list of folder names for top-of-pane display",
    )

    columns: Dict[str, Column] = Field(
        default_factory=dict, description="Physical warehouse columns"
    )
    calculations: Dict[str, Calculation] = Field(
        default_factory=dict, description="Calculated fields and LODs"
    )
    parameters: Dict[str, Parameter] = Field(
        default_factory=dict, description="Global parameters"
    )
    hierarchies: Dict[str, Hierarchy] = Field(
        default_factory=dict, description="Drill-down hierarchies"
    )
    sets: Dict[str, Set] = Field(
        default_factory=dict, description="In/Out member sets"
    )
    groups: Dict[str, Group] = Field(
        default_factory=dict, description="Categorical groupings"
    )
    filters: Dict[str, FilterItem] = Field(
        default_factory=dict, description="Data source & RLS security filters"
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_caption_field(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "caption" in data and "label" not in data:
                data = dict(data)
                data["label"] = data.pop("caption")
            elif "caption" in data and "label" in data:
                data = dict(data)
                data.pop("caption", None)
        return data

    @model_validator(mode="after")
    def validate_cross_entity_rules(self) -> DataSource:
        """Enforce cross-entity consistency rules."""
        col_slugs = set(self.columns.keys())
        calc_slugs = set(self.calculations.keys())
        collision = col_slugs.intersection(calc_slugs)
        if collision:
            raise ValueError(
                f"Slug collision between columns and calculations: {collision}. "
                "Columns and calculations share the same field namespace in Tableau."
            )

        filtered_columns: Dict[str, str] = {}
        for filter_slug, f_item in self.filters.items():
            if isinstance(f_item, CategoricalFilter):
                if f_item.field in filtered_columns:
                    prior_slug = filtered_columns[f_item.field]
                    raise ValueError(
                        f"Duplicate filter on column '{f_item.field}': defined in both"
                        f" '{prior_slug}' and '{filter_slug}'. Tableau permits at most 1"
                        " filter per column."
                    )
                filtered_columns[f_item.field] = filter_slug

        return self
