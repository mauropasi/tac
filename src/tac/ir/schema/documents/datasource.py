"""Root Tableau Engine Data Source representation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..components.connection import ConnectionIR, NamedConnectionIR, ExtractIR
from ..components.tables import (
    RelationIR,
    ObjectGraphIR,
    ColumnBindingIR,
    MetadataRecordIR,
)
from ..components.semantics import (
    FieldIR,
    ParameterIR,
    GroupIR,
    SetIR,
    HierarchyIR,
    FolderIR,
    FilterIR,
)


@dataclass
class DataSourceIR:
    """Root Tableau Engine Data Source representation."""

    name: str                                   # Logical slug e.g. "retail_sales_analytics"
    xml_name: str                               # XML <datasource name="..."> e.g. "federated.0superstore"
    caption: Optional[str] = None
    version: Optional[str] = "18.1"
    source_platform: str = "mac"
    inline: bool = True
    aliases_enabled: bool = False
    live_connection: Optional[ConnectionIR] = None
    named_connections: List[NamedConnectionIR] = field(default_factory=list)
    live_relation: Optional[RelationIR] = None
    extract: Optional[ExtractIR] = None
    object_graph: Optional[ObjectGraphIR] = None
    cols_mapping: List[ColumnBindingIR] = field(default_factory=list)
    metadata_records: List[MetadataRecordIR] = field(default_factory=list)
    fields: List[FieldIR] = field(default_factory=list)
    parameters: List[ParameterIR] = field(default_factory=list)
    groups: List[GroupIR] = field(default_factory=list)
    sets: List[SetIR] = field(default_factory=list)
    hierarchies: List[HierarchyIR] = field(default_factory=list)
    folders: List[FolderIR] = field(default_factory=list)
    filters: List[FilterIR] = field(default_factory=list)
    date_options: Dict[str, str] = field(default_factory=dict)
    change_manifest: List[str] = field(default_factory=list)
    explicit_change_manifest: bool = False


# Backward-compatibility alias
TableauDataSourceIR = DataSourceIR
