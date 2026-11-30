"""IR connection, named connection, and extract definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class NamedConnectionIR:
    """Concrete <named-connection> entry inside <connection class="federated">."""

    name: str                                   # e.g. "snowflake.main", "hyper.extract"
    caption: str                                # e.g. "Snowflake Connection", "Extract"
    class_type: str                             # e.g. "snowflake", "excel-direct", "hyper"
    attributes: Dict[str, str] = field(default_factory=dict)


@dataclass
class ConnectionIR:
    """Database connection specification (<connection class="federated">)."""

    class_type: str                             # e.g. "excel-direct", "hyper", "snowflake", "cloudfile:googledrive-excel-direct"
    connection_type: Optional[str] = None       # e.g. "googledrive" when parsed from XML
    has_named_connections: bool = True
    caption: Optional[str] = None
    server: Optional[str] = None
    port: Optional[int] = None
    database: Optional[str] = None
    schema_name: Optional[str] = None
    warehouse: Optional[str] = None
    username: Optional[str] = None
    authentication: Optional[str] = None
    initial_sql: Optional[str] = None
    file_id: Optional[str] = None
    filename: Optional[str] = None
    sheet: Optional[str] = None
    directory: Optional[str] = None
    path: Optional[str] = None
    custom_attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractRefreshIR:
    """Hyper extract refresh mechanics (<refresh>)."""

    refresh_type: str = "full"                  # "full" | "incremental"
    increment_key: Optional[str] = None         # resolved field ID e.g. "[order_date]"


@dataclass
class ExtractIR:
    """Complete Hyper extract specification as required by Tableau Desktop & Cloud VizQL."""

    enabled: bool = True
    object_id: str = ""
    dbname: str = ""
    units: str = "records"
    count: str = "-1"
    refresh: Optional[ExtractRefreshIR] = None
    relation: Optional[Any] = None              # RelationIR
    cols: List[Any] = field(default_factory=list)               # ColumnBindingIR
    metadata_records: List[Any] = field(default_factory=list)   # MetadataRecordIR
    filters: List[Any] = field(default_factory=list)            # FilterIR
