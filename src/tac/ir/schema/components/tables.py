"""IR relation tree, object graph, metadata records, and column bindings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ColumnBindingIR:
    """Mapping of a field ID to its underlying table and remote column in <cols>."""

    key: str            # e.g. "[order_id]" or "[ID (dim_customer)]"
    table_target: str   # e.g. "Extract" or "orders"
    remote_name: str    # e.g. "order_id" or "ID"

    @property
    def value(self) -> str:
        if self.table_target:
            return f"[{self.table_target}].[{self.remote_name}]"
        return f"[{self.remote_name}]"


@dataclass
class MetadataRecordIR:
    """Tableau driver/Hyper metadata record (<metadata-record class="column">)."""

    local_name: str     # e.g. "[order_id]"
    remote_name: str    # e.g. "order_id"
    parent_name: str    # e.g. "[Extract]" or "[orders]"
    remote_type: str    # e.g. "129" (string), "20" (int), "5" (real), "7" (date)
    local_type: str     # e.g. "string", "integer", "real", "date", "datetime", "boolean"
    ordinal: int        # 0-indexed column order
    aggregation: Optional[str] = None
    contains_null: bool = True
    precision: Optional[int] = None
    width: Optional[int] = None
    object_id: Optional[str] = None


@dataclass
class RelationIR:
    """Physical relation tree: single table, custom SQL, physical join, or collection."""

    type: str                                   # "table" | "text" | "join" | "collection"
    name: str                                   # e.g. "Extract", "orders", "collection"
    table: Optional[str] = None                 # e.g. "[Extract].[Extract]" or "[CORE].[FACT_ORDERS]"
    connection: Optional[str] = None            # e.g. "hyper.extract" or "snowflake.main"
    schema_name: Optional[str] = None
    table_name: Optional[str] = None
    query: Optional[str] = None                 # SQL text for custom SQL (type="text")
    join_type: Optional[str] = None             # "inner", "left", "right", "full"
    on_left: Optional[str] = None
    on_right: Optional[str] = None
    operator: str = "="
    left: Optional[RelationIR] = None
    right: Optional[RelationIR] = None
    children: List[RelationIR] = field(default_factory=list)


@dataclass
class LogicalObjectIR:
    """Tableau 2020.2+ Logical Object inside <object-graph>."""

    id: str                                     # GUID or unique slug, e.g. "orders_123" or "orders"
    caption: str                                # Display label in Tableau Data Pane
    relation: RelationIR                        # Underlying physical relation (context="")
    extract_relation: Optional[RelationIR] = None  # Extract relation (context="extract")
    slug: Optional[str] = None                  # Originating logical table slug


@dataclass
class RelationshipIR:
    """Tableau 2020.2+ contextual relationship ('noodle') between two logical objects."""

    left_object_id: str
    right_object_id: str
    on_left: str
    on_right: str
    operator: str = "="
    cardinality: Optional[str] = "many_to_one"          # "many_to_one" | "one_to_many" | "one_to_one" | "many_to_many" | None
    referential_integrity: Optional[str] = "some"       # "some" | "all" | None
    left_table_slug: Optional[str] = None
    right_table_slug: Optional[str] = None


@dataclass
class ObjectGraphIR:
    """Container for Tableau 2020.2+ object model topology."""

    objects: List[LogicalObjectIR] = field(default_factory=list)
    relationships: List[RelationshipIR] = field(default_factory=list)
