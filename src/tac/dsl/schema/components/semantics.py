"""Tables, Relationships, Columns, Calculations, Parameters, Hierarchies, Sets, Groups, and Filters schema."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union
from ..base import (
    StrictModel,
    DataType,
    Role,
    VisualType,
    Aggregation,
    Cardinality,
    ReferentialIntegrity,
    ComparisonOperator,
    FilterBehavior,
    FiscalMonth,
    GeographicRole,
    ParameterDomainType,
    CalculationClass,
    WeekDay,
    Field,
    AliasChoices,
    field_validator,
    model_validator,
)

_DATA_TYPE_SYNONYMS = {
    "int": "integer",
    "float": "real",
    "number": "real",
    "bool": "boolean",
}


def _normalize_data_type(v: Any) -> Any:
    if isinstance(v, str):
        lower = v.strip().lower()
        return _DATA_TYPE_SYNONYMS.get(lower, lower)
    return v


class DateOptions(StrictModel):
    """Fiscal year and week start calendar settings."""

    fiscal_year_start: Optional[FiscalMonth] = Field(
        None, description="Fiscal year start month (e.g. april)"
    )
    start_of_week: Optional[WeekDay] = Field(
        None, description="Week start day (e.g. monday)"
    )


class DataPaneItem(StrictModel):
    """Shared display and metadata attributes for Tableau Data Pane items."""

    label: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("label", "caption"),
        description="Human display caption in data pane",
    )
    id: Optional[str] = Field(
        None,
        description="Underlying Tableau field name / ID",
    )
    description: Optional[str] = Field(
        None, description="Documentation tooltip / comment"
    )
    folder: Optional[str] = Field(
        None, description="Display folder name in Tableau Data Pane"
    )
    hidden: bool = Field(False, description="Hide field from data pane")
    aliases: Dict[Union[int, str], str] = Field(
        default_factory=dict,
        description="Member aliases (maps raw value to display string)",
    )


class BaseField(DataPaneItem):
    """Shared analytical field attributes for physical columns and calculations."""

    data_type: DataType = Field(
        DataType.REAL,
        description="Data type: string, integer, real, boolean, date, datetime, spatial",
    )
    role: Optional[Role] = Field(
        None,
        description="dimension | measure",
    )
    type: Optional[VisualType] = Field(
        None,
        description="Visual scale (quantitative | nominal | ordinal)",
    )
    aggregation: Optional[Aggregation] = Field(
        None, description="Default aggregation function"
    )
    format: Optional[str] = Field(
        None,
        description="Number or date display format string",
    )
    geographic_role: Optional[GeographicRole] = Field(
        None,
        description=(
            "Geographic role slug: country, state, city, zip_code, postal_code, "
            "county, area_code, cbsa_msa, congressional_district, airport, latitude, longitude"
        ),
    )

    @field_validator("data_type", mode="before")
    @classmethod
    def normalize_dt(cls, v: Any) -> Any:
        return _normalize_data_type(v)


class Table(StrictModel):
    """Tableau-facing logical table binding referencing a physical model."""

    model: Optional[str] = Field(
        None, description="Slug of the physical model in `models:` (defaults to this table's slug)"
    )
    label: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("label", "caption"),
        description="Human display label in data pane",
    )
    id: Optional[str] = Field(
        None, description="Underlying Tableau object ID in <object-graph>"
    )


class Relationship(StrictModel):
    """Contextual relationship ('noodle') between two logical tables."""

    left_table: str = Field(..., description="Slug of left logical table")
    right_table: str = Field(..., description="Slug of right logical table")
    using: Optional[str] = Field(
        None, description="Shorthand column slug when both sides relate on the same column"
    )
    on_left: Optional[str] = Field(None, description="Left table join field slug")
    operator: ComparisonOperator = ComparisonOperator.EQ
    on_right: Optional[str] = Field(None, description="Right table join field slug")
    cardinality: Cardinality = Cardinality.MANY_TO_ONE
    referential_integrity: ReferentialIntegrity = ReferentialIntegrity.SOME

    @model_validator(mode="before")
    @classmethod
    def expand_using_shorthand(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("using"):
            u = data["using"]
            data = dict(data)
            data.setdefault("on_left", u)
            data.setdefault("on_right", u)
        return data

    @field_validator("cardinality", mode="before")
    @classmethod
    def normalize_cardinality(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.replace("-", "_").lower()
        return v


class Column(BaseField):
    """Physical database column definition attached to a logical table."""

    table: Optional[str] = Field(
        None,
        description="Logical table slug in tables: (optional when only 1 table exists)",
    )
    data_type: DataType = Field(
        ...,
        description="Data type: string, integer, real, boolean, date, datetime, spatial",
    )
    role: Role = Field(
        Role.DIMENSION,
        description="dimension | measure (defaults to dimension)",
    )
    remote_name: Optional[str] = Field(
        None,
        description="Remote warehouse column name (defaults to slug if omitted)",
    )

    @model_validator(mode="after")
    def default_visual_type(self) -> Column:
        if self.type is None:
            role_val = self.role.value if isinstance(self.role, Role) else str(self.role)
            self.type = (
                VisualType.QUANTITATIVE.value
                if role_val == Role.MEASURE.value
                else VisualType.NOMINAL.value
            )
        return self


class Calculation(BaseField):
    """Calculated field, Level-of-Detail (LOD) expression, or bin."""

    formula: Optional[str] = Field(
        None, description="Tableau calculation formula expression"
    )
    class_: Optional[CalculationClass] = Field(
        None,
        alias="class",
        description="Calculation class: tableau, categorical-bin, bin",
    )
    column: Optional[str] = Field(None, description="Source column for bin calculations")
    new_bin: Optional[bool] = Field(
        None,
        description="Flag indicating modern Tableau 10+ group usable in calculations",
    )
    bins: Optional[Dict[str, List[Any]]] = Field(None, description="Categorical bin groups")
    decimals: Optional[Union[int, str]] = Field(None, description="Decimals for bin calculation")
    peg: Optional[Union[int, str]] = Field(None, description="Peg for bin calculation")
    size_parameter: Optional[str] = Field(
        None,
        description="Parameter reference for dynamic bin size",
    )

    @model_validator(mode="after")
    def validate_calculation_fields(self) -> Calculation:
        calc_cls = self.class_.value if isinstance(self.class_, CalculationClass) else (self.class_ or "tableau")
        if calc_cls not in ("categorical-bin", "bin") and not (self.formula and str(self.formula).strip()):
            raise ValueError("Calculation requires a non-empty 'formula' unless class is 'bin' or 'categorical-bin'.")
        if self.role is None:
            dt_val = self.data_type.value if isinstance(self.data_type, DataType) else str(self.data_type)
            self.role = (
                Role.MEASURE.value
                if dt_val in ("real", "integer", "boolean")
                else Role.DIMENSION.value
            )
        if self.type is None:
            role_val = self.role.value if isinstance(self.role, Role) else str(self.role)
            self.type = (
                VisualType.QUANTITATIVE.value
                if role_val == Role.MEASURE.value
                else VisualType.NOMINAL.value
            )
        return self


class ParameterRange(StrictModel):
    """Numeric or date range constraints for a parameter."""

    min: Optional[Union[int, float, str]] = Field(None, description="Minimum bound")
    max: Optional[Union[int, float, str]] = Field(None, description="Maximum bound")
    granularity: Optional[Union[int, float, str]] = Field(
        None,
        validation_alias=AliasChoices("granularity", "step"),
        description="Step size / granularity between values",
    )

    @property
    def step(self) -> Optional[Union[int, float, str]]:
        return self.granularity

    @model_validator(mode="after")
    def validate_range(self) -> ParameterRange:
        if self.min is None and self.max is None:
            raise ValueError("ParameterRange must specify at least 'min' or 'max'.")
        if isinstance(self.min, (int, float)) and isinstance(self.max, (int, float)):
            if self.min > self.max:
                raise ValueError(f"ParameterRange min ({self.min}) cannot be greater than max ({self.max}).")
        return self


class Parameter(StrictModel):
    """Global interactive runtime parameter."""

    data_type: DataType = Field(
        ...,
        description="Parameter data type",
    )
    value: Any = Field(
        ...,
        validation_alias=AliasChoices("value", "default"),
        description="Current / default value",
    )
    domain_type: Optional[ParameterDomainType] = Field(
        None,
        description="Domain restriction: all | range | list",
    )
    range: Optional[ParameterRange] = Field(
        None, description="Allowable numeric or date range"
    )
    allowable_values: Optional[List[Any]] = Field(
        None,
        validation_alias=AliasChoices("allowable_values", "values", "options"),
        description="Allowable list of discrete values",
    )
    aliases: Optional[Dict[Union[int, str], str]] = Field(
        None, description="Display aliases for parameter values"
    )
    formula: Optional[str] = Field(
        None, description="Optional parameter formula expression"
    )
    format: Optional[str] = Field(
        None,
        description="Number or date display format string",
    )
    label: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("label", "caption"),
        description="UI display caption",
    )
    description: Optional[str] = Field(None, description="Documentation tooltip")
    id: Optional[str] = Field(None, description="Underlying XML parameter identifier")

    @field_validator("data_type", mode="before")
    @classmethod
    def normalize_dt(cls, v: Any) -> Any:
        return _normalize_data_type(v)

    @property
    def default(self) -> Any:
        return self.value

    @property
    def options(self) -> Optional[List[Any]]:
        return self.allowable_values


class Hierarchy(StrictModel):
    """Drill-down navigation hierarchy."""

    label: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("label", "caption"),
        description="Hierarchy display caption",
    )
    levels: List[str] = Field(
        ...,
        validation_alias=AliasChoices("levels", "fields"),
        description="Ordered list of field slugs in drill-down sequence",
    )

    @property
    def fields(self) -> List[str]:
        return self.levels

    @model_validator(mode="after")
    def validate_non_empty_levels(self) -> Hierarchy:
        if not self.levels:
            raise ValueError("Hierarchy 'levels' must contain at least one field slug.")
        return self


class Set(DataPaneItem):
    """Analytical cohort set (conditional formula or explicit member list)."""

    field: str = Field(
        ...,
        validation_alias=AliasChoices("field", "dimension"),
        description="Target dimension slug",
    )
    formula: Optional[str] = Field(
        None, description="Boolean condition formula (e.g. 'SUM([sales]) > 10000')"
    )
    members: Optional[List[Union[str, int, float, bool]]] = Field(
        None, description="Explicit member values included in the set"
    )

    @model_validator(mode="after")
    def validate_set_definition(self) -> Set:
        if self.formula is None and self.members is None:
            raise ValueError("Set must specify either 'formula' or 'members'.")
        return self


class Group(DataPaneItem):
    """Categorical member grouping (bins)."""

    field: str = Field(
        ...,
        validation_alias=AliasChoices("field", "source_field"),
        description="Target dimension slug",
    )
    groups: Dict[str, List[Union[str, int, float, bool]]] = Field(
        ..., description="Bucket name -> member values list"
    )
    other: Optional[str] = Field(None, description="Optional 'Other' bucket name")
    geographic_role: Optional[GeographicRole] = Field(
        None,
        description="Optional geographic role slug for grouped territories",
    )


class FilterRange(StrictModel):
    """Inclusive min/max bounds for a quantitative or date range filter."""

    min: Optional[Union[int, float, str]] = Field(None, description="Inclusive lower bound")
    max: Optional[Union[int, float, str]] = Field(None, description="Inclusive upper bound")

    @model_validator(mode="after")
    def validate_bounds(self) -> FilterRange:
        if self.min is None and self.max is None:
            raise ValueError("Filter range must specify at least one of 'min' or 'max'.")
        if isinstance(self.min, (int, float)) and isinstance(self.max, (int, float)):
            if self.min > self.max:
                raise ValueError(f"FilterRange min ({self.min}) cannot be greater than max ({self.max}).")
        return self


class RangeFilter(StrictModel):
    """Quantitative or date range filter."""

    field: str = Field(..., description="Target field slug")
    range: FilterRange = Field(..., description="Range bounds (min and/or max)")


class CategoricalFilter(StrictModel):
    """Categorical member inclusion/exclusion filter."""

    field: str = Field(..., description="Target column slug")
    behavior: FilterBehavior = Field(
        FilterBehavior.INCLUDE, description="include | exclude"
    )
    values: List[Union[str, int, float, bool]] = Field(
        ..., description="Filtered member values"
    )
    formula: Optional[str] = Field(
        None, description="Optional accompanying boolean condition formula"
    )


class FormulaFilter(StrictModel):
    """Raw security (RLS) or calculated boolean filter expression."""

    field: Optional[str] = Field(None, description="Optional target column slug")
    formula: str = Field(
        ..., description="Boolean formula (e.g. ISMEMBEROF('Finance'))"
    )


FilterItem = Union[RangeFilter, CategoricalFilter, FormulaFilter]
