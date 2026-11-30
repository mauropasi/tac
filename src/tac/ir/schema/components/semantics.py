"""IR field, calculation, parameter, group, set, hierarchy, and filter definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FieldIR:
    """Physical warehouse column or calculated field (<column>)."""

    id: str                                     # Tableau internal name, e.g. "[order_id]", "[Calculation_profit_ratio]"
    slug: Optional[str] = None                  # Logical YAML slug (for deterministic ordering & resolution)
    caption: Optional[str] = None
    datatype: str = "string"
    role: str = "dimension"
    type: str = "nominal"
    is_calculation: bool = False
    id_explicit: bool = False
    datatype_customized: bool = False
    formula: Optional[str] = None
    calc_class: str = "tableau"
    aggregation: Optional[str] = None
    default_format: Optional[str] = None
    semantic_role: Optional[str] = None
    hidden: bool = False
    folder: Optional[str] = None
    aliases: Dict[str, str] = field(default_factory=dict)
    bins: Dict[str, List[str]] = field(default_factory=dict)
    column_ref: Optional[str] = None
    size_parameter: Optional[str] = None
    new_bin: bool = False
    decimals: Optional[str] = None
    peg: Optional[str] = None
    remote_name: Optional[str] = None
    table_slug: Optional[str] = None
    table_id: Optional[str] = None


@dataclass
class ParameterIR:
    """Global interactive parameter field."""

    id: str                                     # e.g. "[target_margin]"
    caption: str
    slug: Optional[str] = None
    id_explicit: bool = False
    datatype: str = "real"
    role: str = "measure"
    type: str = "quantitative"
    value: Any = None
    formula: Optional[str] = None
    default_format: Optional[str] = None
    domain_type: Optional[str] = None
    range_min: Optional[Any] = None
    range_max: Optional[Any] = None
    range_granularity: Optional[Any] = None
    range_extra: Dict[str, Any] = field(default_factory=dict)
    allowable_values: Optional[List[Any]] = None
    aliases: Dict[str, str] = field(default_factory=dict)


@dataclass
class GroupIR:
    """Categorical member grouping (<group> without filter-group builder)."""

    id: str                                     # e.g. "[sales_territory]"
    caption: str
    field_id: str                               # e.g. "[country]"
    buckets: Dict[str, List[Any]] = field(default_factory=dict)
    other_bucket: Optional[str] = None
    slug: Optional[str] = None


@dataclass
class SetIR:
    """Analytical cohort set (<group user:ui-builder="filter-group">)."""

    id: str                                     # e.g. "[High Value Customers]"
    caption: str
    field_id: str                               # e.g. "[customer_id]"
    formula: Optional[str] = None
    members: List[Any] = field(default_factory=list)
    slug: Optional[str] = None
    id_explicit: bool = False


@dataclass
class HierarchyIR:
    """Drill-down hierarchy definition (<drill-path>)."""

    name: str                                   # Display name in <drill-path name="...">
    levels: List[str] = field(default_factory=list)
    slug: Optional[str] = None


@dataclass
class FolderIR:
    """Data pane display folder (<folder>)."""

    name: str
    fields: List[str] = field(default_factory=list)


@dataclass
class FilterIR:
    """Data source or RLS security filter (<filter>)."""

    field_id: str                               # e.g. "[order_date]" (or "" for pure formula)
    filter_class: str = "categorical"           # "quantitative" | "categorical"
    range_min: Optional[Any] = None
    range_max: Optional[Any] = None
    formula: Optional[str] = None
    behavior: str = "include"                   # "include" | "exclude"
    values: Optional[List[Any]] = None
    slug: Optional[str] = None
