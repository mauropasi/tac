"""Calculations, Columns, Parameters, Hierarchies, and Analytical Filters schema."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union
from .base import (
    StrictModel,
    DataType,
    Role,
    VisualType,
    Aggregation,
    FilterBehavior,
    GeographicRole,
    Field,
    AliasChoices,
)


class Column(StrictModel):
    """Physical database column override."""

    table: Optional[str] = Field(
        None,
        description="Logical table slug this column belongs to in multi-table models",
    )
    remote_name: Optional[str] = Field(
        None,
        description="Remote warehouse column name (defaults to slug if omitted)",
    )
    data_type: DataType = Field(..., description="Data type")
    role: Role = Field(..., description="dimension | measure")
    type: VisualType = Field(VisualType.NOMINAL, description="Visual scale type")
    label: Optional[str] = Field(
        None, description="Human display caption in data pane"
    )
    description: Optional[str] = Field(
        None, description="Documentation tooltip / comment"
    )
    folder: Optional[str] = Field(
        None, description="Flat folder name (auto-registers folder)"
    )
    aggregation: Optional[Aggregation] = Field(
        None, description="Default aggregation function"
    )
    format: Optional[str] = Field(
        None, description="Number or date display format string"
    )
    geographic_role: Optional[Union[GeographicRole, str]] = Field(
        None,
        description=(
            "Geographic role slug: country, state, city, zip_code, county, "
            "area_code, cbsa_msa, congressional_district, airport, latitude, longitude"
        ),
    )
    sort: Optional[Dict[str, Any]] = Field(
        None, description="Member sort order configuration"
    )
    colors: Optional[Dict[str, Any]] = Field(
        None, description="Palette and member color mapping"
    )
    aliases: Dict[Union[int, str], str] = Field(
        default_factory=dict,
        description="Member aliases (maps raw DB value to display string)",
    )
    hidden: bool = Field(False, description="Hide field from data pane")


class Calculation(StrictModel):
    """Calculated field or Level-of-Detail (LOD) expression."""

    formula: str = Field(
        ..., description="Tableau calculation formula expression"
    )
    role: Role = Field(..., description="dimension | measure")
    data_type: Optional[DataType] = Field(
        None, description="Explicit return data type"
    )
    type: VisualType = Field(VisualType.QUANTITATIVE, description="Visual scale")
    label: Optional[str] = Field(
        None, description="Human display caption in data pane"
    )
    description: Optional[str] = Field(
        None, description="Documentation tooltip / comment"
    )
    folder: Optional[str] = Field(
        None, description="Flat folder name (auto-registers folder)"
    )
    aggregation: Optional[Aggregation] = Field(
        None, description="Default aggregation"
    )
    format: Optional[str] = Field(
        None, description="Number or date display format string"
    )
    id: Optional[str] = Field(
        None,
        description=(
            "Legacy Tableau internal GUID [Calculation_...] for zero-break"
            " overwrites"
        ),
    )
    class_: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("class", "class_"),
        description="Calculation class: tableau, categorical-bin, bin",
    )
    column: Optional[str] = Field(None, description="Source column for bin calculations")
    new_bin: Optional[bool] = Field(
        None,
        validation_alias=AliasChoices("new_bin", "new-bin"),
        description="Flag indicating modern Tableau 10+ group usable in calculations",
    )
    bins: Optional[Dict[str, List[Any]]] = Field(None, description="Categorical bin groups")
    decimals: Optional[Union[int, str]] = Field(None, description="Decimals for bin calculation")
    peg: Optional[Union[int, str]] = Field(None, description="Peg for bin calculation")
    size_parameter: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("size_parameter", "size-parameter"),
        description="Parameter reference for dynamic bin size",
    )
    hidden: bool = Field(False, description="Hide field from data pane")


class ParameterRange(StrictModel):
    min: Union[int, float]
    max: Union[int, float]
    step: Optional[Union[int, float]] = None


class Parameter(StrictModel):
    """Global runtime variable."""

    data_type: DataType = Field(..., description="Parameter data type")
    default: Any = Field(..., description="Initial / default value")
    label: Optional[str] = Field(None, description="UI caption")
    description: Optional[str] = Field(None, description="Documentation tooltip")
    format: Optional[str] = Field(
        None, description="Number or date display format string"
    )
    options: Optional[List[Any]] = Field(
        None, description="Allowable list of values"
    )
    range: Optional[ParameterRange] = Field(
        None, description="Allowable numeric range"
    )


class Hierarchy(StrictModel):
    """Drill-down navigation hierarchy."""

    label: Optional[str] = Field(None, description="Hierarchy display caption")
    fields: List[str] = Field(
        ..., description="Ordered list of field slugs in drill sequence"
    )


class Set(StrictModel):
    """Analytical cohort set."""

    field: str = Field(
        ...,
        validation_alias=AliasChoices("field", "dimension"),
        description="Target dimension slug",
    )
    label: Optional[str] = Field(None, description="Set display caption")
    members: List[str] = Field(
        ..., description="Explicit member values included in the set"
    )


class Group(StrictModel):
    """Categorical member grouping."""

    field: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("field", "source_field"),
        description="Target dimension slug",
    )
    label: Optional[str] = Field(None, description="Group display caption")
    groups: Dict[str, List[str]] = Field(
        ..., description="Bucket name -> member values list"
    )
    other: Optional[str] = Field(None, description="Optional 'Other' bucket name")


class CategoricalFilter(StrictModel):
    """Categorical member inclusion/exclusion filter."""

    field: str = Field(..., description="Target column slug")
    behavior: FilterBehavior = Field(
        FilterBehavior.INCLUDE, description="include | exclude"
    )
    values: List[Union[str, int, float, bool]] = Field(
        ..., description="Filtered member values"
    )


class FormulaFilter(StrictModel):
    """Raw security or calculated filter expression."""

    formula: str = Field(
        ..., description="Boolean formula (e.g. ISMEMBEROF('Finance'))"
    )


FilterItem = Union[CategoricalFilter, FormulaFilter]
