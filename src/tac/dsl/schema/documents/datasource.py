"""Root Tableau Data Source Specification (.tds / .tdsx)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from ..base import StrictModel, Field, AliasChoices, model_validator
from ..components.connection import Connection
from ..components.extract import Extract
from ..components.sources import Model
from ..components.semantics import (
    DateOptions,
    Table,
    Relationship,
    Column,
    Calculation,
    Parameter,
    Hierarchy,
    Set,
    Group,
    FilterItem,
)


class DataSourceSources(StrictModel):
    """Schema for `sources.yaml` (physical connections, extract, and data models)."""

    connections: Dict[str, Connection] = Field(
        ..., description="Named database or file connections keyed by slug"
    )
    extract: Optional[Extract] = None
    models: Dict[str, Model] = Field(
        ...,
        description="Composable physical data models keyed by model slug",
    )


class DataSourceSemantics(StrictModel):
    """Schema for `semantics.yaml` (identity, logical tables, relationships, columns, and semantics)."""

    name: str = Field(..., description="Published data source identifier / slug")
    id: Optional[str] = Field(None, description="Underlying XML name or connection identifier")
    caption: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("caption", "label"),
        description="Human display caption for data source",
    )
    version: Optional[str] = Field("18.1", description="Target Tableau XML version")
    description: Optional[str] = Field(None, description="Documentation description")
    date_options: Optional[DateOptions] = Field(
        None, description="Fiscal year and week start settings"
    )
    tables: Dict[str, Table] = Field(
        default_factory=dict,
        description="Tableau-facing logical table bindings referencing `models:`",
    )
    relationships: List[Relationship] = Field(
        default_factory=list, description="Logical relationship noodles between tables"
    )
    columns: Dict[str, Column] = Field(
        default_factory=dict,
        description="Physical warehouse columns keyed by column slug",
    )
    folders: List[str] = Field(
        default_factory=list,
        description="Explicit folder display ordering in Tableau Data Pane",
    )
    hierarchies: Dict[str, Hierarchy] = Field(
        default_factory=dict, description="Drill-down hierarchies"
    )
    calculations: Dict[str, Calculation] = Field(
        default_factory=dict, description="Business calculations and LODs"
    )
    parameters: Dict[str, Parameter] = Field(
        default_factory=dict, description="Global interactive parameters"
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


class DataSource(DataSourceSources, DataSourceSemantics):
    """Combined single-file or merged-directory Tableau Data Source Specification (.tds / .tdsx)."""

    @property
    def connection(self) -> Optional[Connection]:
        return next(iter(self.connections.values()), None)

    @property
    def label(self) -> Optional[str]:
        return self.caption

    @property
    def all_columns(self) -> Dict[str, Column]:
        return dict(self.columns)

    @model_validator(mode="before")
    @classmethod
    def normalize_caption_alias(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            if "connections" not in data and "connection" in data and isinstance(data["connection"], dict):
                data["connections"] = {"main": data.pop("connection")}
            if "caption" not in data and "label" in data:
                data["caption"] = data.pop("label")
            elif "caption" in data and "label" in data:
                data.pop("label", None)
            if isinstance(data.get("tables"), dict):
                data["tables"] = {k: ({} if v is None else v) for k, v in data["tables"].items()}
        return data

    @model_validator(mode="after")
    def validate_cross_entity_rules(self) -> DataSource:
        """Enforce cross-entity semantic consistency rules."""
        if not self.all_columns and not self.calculations:
            raise ValueError("Datasource must define at least one column or calculation.")
        if _SKIP_CROSS_ENTITY_RECHECK:
            return self
        from ...validator import validate_datasource

        raw_dict = self.model_dump(by_alias=True, exclude_none=True)
        errs = validate_datasource(raw_dict, run_schema_model=False)
        if errs:
            raise ValueError("; ".join(errs))
        return self

    @classmethod
    def _from_semantically_validated(cls, data: Dict[str, Any]) -> DataSource:
        """Construct a `DataSource` after `validate_datasource` has already checked semantic rules."""
        global _SKIP_CROSS_ENTITY_RECHECK
        prev = _SKIP_CROSS_ENTITY_RECHECK
        _SKIP_CROSS_ENTITY_RECHECK = True
        try:
            return cls.model_validate(data)
        finally:
            _SKIP_CROSS_ENTITY_RECHECK = prev


_SKIP_CROSS_ENTITY_RECHECK = False
