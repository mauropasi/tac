"""Tableau Intermediate Representation (IR) Layer.

Decouples the user-facing YAML DSL from Tableau's XML serialization and
enforces Tableau Desktop and VizQL Cloud engine invariants in a single place.
"""

from typing import Any

from .schema import (
    DataSourceIR,
    TableauDataSourceIR,
    WorkbookIR,
    TableauWorkbookIR,
    NamedConnectionIR,
    ConnectionIR,
    ExtractRefreshIR,
    ExtractIR,
    RelationIR,
    LogicalObjectIR,
    RelationshipIR,
    ObjectGraphIR,
    FieldIR,
    ParameterIR,
    GroupIR,
    SetIR,
    HierarchyIR,
    FolderIR,
    FilterIR,
    ColumnBindingIR,
    MetadataRecordIR,
)
from .rules import enforce_engine_invariants


def __getattr__(name: str) -> Any:
    if name == "dsl_to_ir":
        from ..compiler.datasource.dsl_to_ir import dsl_to_ir
        return dsl_to_ir
    if name == "ir_to_dsl":
        from ..decompiler.datasource.ir_to_dsl import ir_to_dsl
        return ir_to_dsl
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DataSourceIR",
    "TableauDataSourceIR",
    "WorkbookIR",
    "TableauWorkbookIR",
    "NamedConnectionIR",
    "ConnectionIR",
    "ExtractRefreshIR",
    "ExtractIR",
    "RelationIR",
    "LogicalObjectIR",
    "RelationshipIR",
    "ObjectGraphIR",
    "FieldIR",
    "ParameterIR",
    "GroupIR",
    "SetIR",
    "HierarchyIR",
    "FolderIR",
    "FilterIR",
    "ColumnBindingIR",
    "MetadataRecordIR",
    "enforce_engine_invariants",
    "dsl_to_ir",
    "ir_to_dsl",
]
