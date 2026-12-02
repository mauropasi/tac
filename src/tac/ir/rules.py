"""Tableau Engine Invariants & Normalization Rules.

Codifies tribal knowledge and exact engine invariants for Tableau Cloud
and Desktop compatibility into a single, testable pass over TableauDataSourceIR.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from ..utils.naming import (
    TABLEAU_TYPE_MAP,
    slugify,
    resolve_formula_references,
    normalize_slug_to_geographic_role,
    normalize_slug_to_aggregation,
)
from .schema import (
    DataSourceIR,
    TableauDataSourceIR,
    NamedConnectionIR,
    RelationIR,
    ColumnBindingIR,
    MetadataRecordIR,
    FieldIR,
    FolderIR,
)

DEFAULT_MANIFEST_TAGS = [
    "ObjectModelEncapsulateLegacy",
    "ObjectModelExtractV2",
    "ObjectModelRelationshipPerfOptions",
    "ObjectModelTableType",
    "SchemaViewerObjectModel",
]


def enforce_engine_invariants(ir: TableauDataSourceIR) -> None:
    """Apply all Tableau Cloud and Desktop engine invariants to the IR in-place."""
    _normalize_connections(ir)
    _disambiguate_columns(ir)
    _normalize_field_enums(ir)
    _resolve_references(ir)
    _sync_bindings_and_metadata(ir)
    _normalize_extract(ir)
    _normalize_manifest(ir)


def _normalize_relation_tree(rel: RelationIR, nc_name: str, conn_type: str, default_schema: Optional[str]) -> None:
    """Ensure physical table relations carry connection names and Excel/Drive '$' sheet suffixes."""
    if rel.type == "join":
        if rel.left:
            _normalize_relation_tree(rel.left, nc_name, conn_type, default_schema)
        if rel.right:
            _normalize_relation_tree(rel.right, nc_name, conn_type, default_schema)
    elif rel.type == "collection":
        for child in rel.children:
            _normalize_relation_tree(child, nc_name, conn_type, default_schema)
    elif rel.type == "text":
        if not rel.connection:
            rel.connection = nc_name
    elif rel.type == "table":
        if rel.connection == "hyper.extract" or rel.table == "[Extract].[Extract]":
            return
        if not rel.connection:
            rel.connection = nc_name
        t_clean = str(rel.table_name or rel.name).strip("[]")
        if (
            conn_type.startswith("cloudfile:googledrive")
            or conn_type.startswith("googledrive")
            or conn_type.startswith("excel")
            or "excel" in conn_type
        ) and not t_clean.strip("'\"").endswith("$"):
            if len(t_clean) >= 2 and t_clean[0] == t_clean[-1] and t_clean[0] in ("'", '"'):
                t_clean = f"{t_clean[:-1]}${t_clean[-1]}"
            else:
                t_clean = f"{t_clean}$"
        s_name = rel.schema_name or default_schema
        rel.table = f"[{s_name}].[{t_clean}]" if s_name else f"[{t_clean}]"


def build_named_connection_ir(
    conn: ConnectionIR,
    ds_name: str = "",
    conn_slug: str = "main",
) -> NamedConnectionIR:
    """Build a `NamedConnectionIR` with Tableau-standard vendor attributes from a `ConnectionIR`."""
    c_type = conn.class_type
    if c_type in ("excel-direct", "textscan", "hyper") and str(conn.authentication or "").lower() == "oauth":
        conn.authentication = None

    nc_name = f"{c_type}.{conn_slug}"
    nc_caption = conn.caption or (
        "Google Drive" if "googledrive" in c_type else f"{c_type.title()} Connection"
    )
    attrs: Dict[str, str] = {}
    if c_type == "excel-direct":
        attrs.update({
            "cleaning": "no",
            "compat": "no",
            "dataRefreshTime": "",
            "interpretationMode": "0",
            "validate": "no",
            "workgroup-auth-mode": "as-is",
        })
        if conn.filename:
            attrs["filename"] = str(conn.filename)
    elif c_type == "cloudfile:googledrive-excel-direct":
        attrs.update({
            "connection-type": "googledrive",
            "authentication": "oauth",
            "cleaning": "no",
            "compat": "no",
            "dataRefreshTime": "",
            "interpretationMode": "0",
            "server": "",
            "server-oauth": "server-custom",
            "validate": "no",
            "cloudFileExtension": "xlsx",
            "cloudFileMetadata_-_folder": "root",
            "cloudFileProvider": "googledrive",
        })
        if conn.file_id:
            attrs["cloudFileId"] = str(conn.file_id)
            attrs["cloudFileRequestURL"] = (
                f"https://www.googleapis.com/drive/v3/files/{conn.file_id}"
                "/export?mimeType=application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        fname = conn.filename or (f"{ds_name}.xlsx" if ds_name else "data.xlsx")
        if not str(fname).endswith(".xlsx"):
            fname = f"{fname}.xlsx"
        attrs["cloudFileName"] = str(fname)
        attrs["filename"] = str(fname)
    elif c_type == "textscan" and conn.filename:
        attrs["filename"] = str(conn.filename)
    else:
        if conn.file_id:
            attrs["cloudFileId"] = str(conn.file_id)
        if conn.filename:
            attrs["filename"] = str(conn.filename)

    for xml_attr, val in [
        ("server", conn.server),
        ("dbname", conn.database),
        ("schema", conn.schema_name),
        ("warehouse", conn.warehouse),
        ("username", conn.username),
        ("initial-sql", conn.initial_sql),
    ]:
        if val is not None:
            attrs[xml_attr] = str(val)

    if conn.port is not None:
        attrs["port"] = str(conn.port)
    if conn.directory is not None:
        attrs["directory"] = str(conn.directory)
    if conn.path is not None:
        attrs["path"] = str(conn.path)
    for k, v in conn.custom_attributes.items():
        if v is not None:
            attrs[str(k)] = str(v)

    return NamedConnectionIR(
        name=nc_name,
        caption=str(nc_caption),
        class_type=c_type,
        attributes=attrs,
    )


def _normalize_connections(ir: TableauDataSourceIR) -> None:
    """Enforce connection auth safety, synthesize named-connections, and bind relations."""
    conn = ir.live_connection
    if not conn:
        return

    c_type = conn.class_type
    # Rule: Never leak OAuth authentication onto local or flatfile connectors
    if c_type in ("excel-direct", "textscan", "hyper") and str(conn.authentication or "").lower() == "oauth":
        conn.authentication = None

    if not conn.has_named_connections:
        return

    nc_name = ir.named_connections[0].name if ir.named_connections else f"{c_type}.main"
    if not ir.named_connections:
        ir.named_connections.append(build_named_connection_ir(conn, ir.name or "", "main"))

    # Check if single-table datasource binds directly to hyper.extract
    has_multi_table = bool(ir.object_graph and len(ir.object_graph.objects) > 1)
    if (
        not has_multi_table
        and ir.extract
        and ir.extract.dbname
        and ir.live_relation
        and ir.live_relation.type == "table"
    ):
        raw_tname = str(ir.live_relation.table_name or ir.live_relation.name or "").rstrip("$")
        if ir.live_relation.name.lower() == "extract" or raw_tname.lower() == "extract":
            existing_hyper_nc = next(
                (
                    nc.name
                    for nc in ir.named_connections
                    if nc.class_type == "hyper"
                    and (not ir.live_relation.connection or nc.name == ir.live_relation.connection)
                ),
                None,
            )
            target_conn = existing_hyper_nc or "hyper.extract"
            if target_conn == "hyper.extract" and not any(nc.name == "hyper.extract" for nc in ir.named_connections):
                ir.named_connections.append(
                    NamedConnectionIR(
                        name="hyper.extract",
                        caption="Extract",
                        class_type="hyper",
                        attributes={
                            "authentication": "auth-none",
                            "author-locale": "en_US",
                            "dbname": ir.extract.dbname,
                            "default-settings": "yes",
                        },
                    )
                )
            ir.live_relation = RelationIR(
                type="table",
                name="Extract",
                schema_name="Extract",
                table_name="Extract",
                table="[Extract].[Extract]",
                connection=target_conn,
            )

    if ir.live_relation:
        _normalize_relation_tree(ir.live_relation, nc_name, c_type, conn.schema_name)

    if ir.object_graph:
        for obj in ir.object_graph.objects:
            _normalize_relation_tree(obj.relation, nc_name, c_type, obj.relation.schema_name)


def _disambiguate_columns(ir: TableauDataSourceIR) -> None:
    """Rule: Disambiguate colliding physical column IDs across multi-table models."""
    seen_ids: Set[str] = set()
    for f in ir.fields:
        if f.is_calculation:
            continue
        if not f.id.startswith("["):
            f.id = f"[{f.id}]"
        if f.id in seen_ids and not f.id_explicit:
            base = f.id.strip("[]")
            tbl_tag = f.table_id or f.table_slug or "table"
            f.id = f"[{base} ({tbl_tag})]"
        seen_ids.add(f.id)


def _normalize_field_enums(ir: TableauDataSourceIR) -> None:
    """Normalize C++ aggregation enumerations and geographic semantic roles."""
    for f in ir.fields:
        if not f.id.startswith("["):
            f.id = f"[{f.id}]"
        if f.aggregation is not None:
            f.aggregation = normalize_slug_to_aggregation(str(f.aggregation))
        if f.semantic_role is not None:
            f.semantic_role = normalize_slug_to_geographic_role(str(f.semantic_role))


def _resolve_field_id(target_f: str, slug_to_id: Dict[str, str]) -> str:
    if not target_f:
        return ""
    f_slug = slugify(target_f)
    if target_f in slug_to_id:
        target_f = slug_to_id[target_f]
    elif f"[{target_f}]" in slug_to_id:
        target_f = slug_to_id[f"[{target_f}]"]
    elif f_slug in slug_to_id:
        target_f = slug_to_id[f_slug]
    if target_f and not target_f.startswith("["):
        target_f = f"[{target_f}]"
    return target_f


def _resolve_references(ir: TableauDataSourceIR) -> None:
    """Resolve all slug references in formulas, bins, sets, groups, hierarchies, folders, filters, and relationships."""
    slug_to_id: Dict[str, str] = {}
    per_table_col_id: Dict[Tuple[str, str], str] = {}

    for f in ir.fields:
        if f.is_calculation:
            if f.slug:
                slug_to_id[f.slug] = f.id
                slug_to_id[f"[{f.slug}]"] = f.id
            else:
                slug_to_id[f.id.strip("[]")] = f.id

    for f in ir.fields:
        if not f.is_calculation:
            if f.slug:
                slug_to_id[f.slug] = f.id
                slug_to_id[f"[{f.slug}]"] = f.id
                if f.table_slug:
                    per_table_col_id[(f.table_slug, f.slug)] = f.id
                if f.table_id:
                    per_table_col_id[(f.table_id, f.slug)] = f.id
            if f.remote_name:
                rem = str(f.remote_name)
                slug_to_id.setdefault(slugify(rem), f.id)
                slug_to_id.setdefault(rem, f.id)
                slug_to_id.setdefault(f"[{rem}]", f.id)
                if f.table_slug:
                    per_table_col_id[(f.table_slug, rem)] = f.id
                    per_table_col_id[(f.table_slug, slugify(rem))] = f.id
                if f.table_id:
                    per_table_col_id[(f.table_id, rem)] = f.id
                    per_table_col_id[(f.table_id, slugify(rem))] = f.id

    field_slug_to_id: Dict[str, str] = dict(slug_to_id)

    for p in ir.parameters:
        if not p.id.startswith("["):
            p.id = f"[{p.id}]"
        target_ref = f"[Parameters].{p.id}"
        if p.slug:
            slug_to_id.setdefault(p.slug, target_ref)
            slug_to_id.setdefault(f"[{p.slug}]", target_ref)

    for s in ir.sets:
        if s.slug:
            slug_to_id.setdefault(s.slug, s.id)
            slug_to_id.setdefault(f"[{s.slug}]", s.id)

    for g in ir.groups:
        if g.slug:
            slug_to_id.setdefault(g.slug, g.id)
            slug_to_id.setdefault(f"[{g.slug}]", g.id)

    # 1. Calculations & Bins
    for f in ir.fields:
        if not f.is_calculation:
            continue
        if f.formula and slug_to_id:
            f.formula = resolve_formula_references(f.formula, slug_to_id)
        if f.column_ref:
            col_ref = str(f.column_ref)
            col_slug = slugify(col_ref)
            if col_slug in field_slug_to_id:
                col_ref = field_slug_to_id[col_slug]
            elif col_ref in field_slug_to_id:
                col_ref = field_slug_to_id[col_ref]
            elif not col_ref.startswith("["):
                col_ref = f"[{col_ref}]"
            f.column_ref = col_ref
        if f.size_parameter:
            param_ref = str(f.size_parameter)
            if param_ref in slug_to_id:
                param_ref = slug_to_id[param_ref]
            f.size_parameter = param_ref

    # 2. Groups & Sets
    for g in ir.groups:
        g.field_id = _resolve_field_id(g.field_id, field_slug_to_id)

    for s in ir.sets:
        s.field_id = _resolve_field_id(s.field_id, field_slug_to_id)
        if s.formula and slug_to_id:
            s.formula = resolve_formula_references(s.formula, slug_to_id)

    # 3. Hierarchies
    for h in ir.hierarchies:
        h.levels = [_resolve_field_id(str(lvl), field_slug_to_id) for lvl in h.levels]

    # 4. Folders: assemble field memberships in declared order (columns first, then calculations)
    folder_order = [fld.name for fld in ir.folders if fld.name]
    explicit_items_by_folder = {fld.name: list(fld.fields) for fld in ir.folders if fld.fields}
    folder_map: Dict[str, List[str]] = {name: [] for name in folder_order}
    for f in ir.fields:
        if f.folder:
            folder_map.setdefault(f.folder, []).append(f.id)
    for f_name, explicit_members in explicit_items_by_folder.items():
        if not folder_map.get(f_name):
            folder_map[f_name] = [_resolve_field_id(m, field_slug_to_id) for m in explicit_members]
    ir.folders = [FolderIR(name=k, fields=v) for k, v in folder_map.items() if v]

    # 5. Filters (datasource & extract)
    all_filters = list(ir.filters) + (list(ir.extract.filters) if ir.extract else [])
    for flt in all_filters:
        if flt.field_id:
            flt.field_id = _resolve_field_id(flt.field_id, field_slug_to_id)
        if flt.formula and slug_to_id:
            flt.formula = resolve_formula_references(flt.formula, slug_to_id)

    # 6. Object-graph relationships
    if ir.object_graph:
        for rel in ir.object_graph.relationships:
            left_f = str(rel.on_left).strip()
            right_f = str(rel.on_right).strip()
            for pfx in [f"[{rel.left_object_id}].", f"{rel.left_object_id}.", f"[{rel.left_table_slug}].", f"{rel.left_table_slug}."]:
                if pfx and left_f.startswith(pfx):
                    left_f = left_f[len(pfx):]
                    break
            for pfx in [f"[{rel.right_object_id}].", f"{rel.right_object_id}.", f"[{rel.right_table_slug}].", f"{rel.right_table_slug}."]:
                if pfx and right_f.startswith(pfx):
                    right_f = right_f[len(pfx):]
                    break
            left_clean = left_f.strip("[]")
            right_clean = right_f.strip("[]")
            left_tbl_key = rel.left_table_slug or rel.left_object_id
            right_tbl_key = rel.right_table_slug or rel.right_object_id
            rel.on_left = per_table_col_id.get((left_tbl_key, left_clean), f"[{left_clean}]")
            rel.on_right = per_table_col_id.get((right_tbl_key, right_clean), f"[{right_clean}]")

    # 7. Extract increment_key
    if ir.extract and ir.extract.refresh and ir.extract.refresh.increment_key:
        ir.extract.refresh.increment_key = _resolve_field_id(ir.extract.refresh.increment_key, slug_to_id)


def _build_metadata_record(
    field: FieldIR,
    remote_name: str,
    parent_name: str,
    ordinal: int,
    object_id: Optional[str] = None,
) -> MetadataRecordIR:
    """Construct a normalized Tableau driver/Hyper `<metadata-record>` for a physical field."""
    dt = str(field.datatype or "string").lower()
    rem_type, loc_type, def_agg = TABLEAU_TYPE_MAP.get(dt, ("129", "string", "Count"))
    agg_val = (
        normalize_slug_to_aggregation(str(field.aggregation))
        if field.aggregation
        else def_agg
    )
    return MetadataRecordIR(
        local_name=field.id,
        remote_name=remote_name,
        parent_name=parent_name,
        remote_type=rem_type,
        local_type=loc_type,
        ordinal=ordinal,
        aggregation=agg_val,
        contains_null=True,
        object_id=object_id,
    )


def _sync_bindings_and_metadata(ir: TableauDataSourceIR) -> None:
    """Synthesize <cols> bindings and <metadata-records> deterministically from physical FieldIRs."""
    if not ir.live_connection:
        return

    phys_fields: List[FieldIR] = [f for f in ir.fields if not f.is_calculation]
    if not phys_fields:
        return

    is_hyper_extract_live = bool(ir.live_relation and ir.live_relation.connection == "hyper.extract")
    has_multi_table = bool(ir.object_graph and len(ir.object_graph.objects) > 1)
    first_tbl = phys_fields[0].table_slug or "Extract"

    sorted_phys = sorted(phys_fields, key=lambda f: f.slug or f.id.strip("[]"))

    cols_mapping: List[ColumnBindingIR] = []
    metadata_records: List[MetadataRecordIR] = []

    for ordinal, f in enumerate(sorted_phys):
        rem_name = f.remote_name or f.slug or f.id.strip("[]")
        if is_hyper_extract_live:
            tbl_target = "Extract"
        elif not has_multi_table:
            tbl_target = f.table_slug or first_tbl
        else:
            tbl_target = f.table_slug or first_tbl

        cols_mapping.append(
            ColumnBindingIR(
                key=f.id,
                table_target=tbl_target,
                remote_name=rem_name,
            )
        )

        obj_id_val = f"[{f.table_id or tbl_target}]" if has_multi_table else None
        metadata_records.append(
            _build_metadata_record(
                field=f,
                remote_name=rem_name,
                parent_name=f"[{tbl_target}]",
                ordinal=ordinal,
                object_id=obj_id_val,
            )
        )

    ir.cols_mapping = cols_mapping
    ir.metadata_records = metadata_records


def _normalize_extract(ir: TableauDataSourceIR) -> None:
    """Enforce Hyper extract table naming and VizQL Cloud headless metadata invariants."""
    has_multi_table = bool(ir.object_graph and len(ir.object_graph.objects) > 1)
    has_active_extract = bool(ir.extract and ir.extract.enabled)

    # Multi-table object-graph objects carry <properties context="extract"> when extract is enabled
    if ir.object_graph and has_active_extract:
        for obj in ir.object_graph.objects:
            obj.extract_relation = RelationIR(
                type="table",
                name=obj.id,
                table=f"[Extract].[{obj.id}]",
            )

    if not ir.extract or not ir.extract.dbname:
        return

    phys_fields: List[FieldIR] = sorted(
        [f for f in ir.fields if not f.is_calculation],
        key=lambda f: f.slug or f.id.strip("[]"),
    )

    if not has_multi_table:
        # INVARIANT: Single-table Hyper extract is ALWAYS [Extract].[Extract]
        ir.extract.relation = RelationIR(
            type="table",
            name="Extract",
            table="[Extract].[Extract]",
        )
        ext_cols: List[ColumnBindingIR] = []
        ext_records: List[MetadataRecordIR] = []
        for ordinal, f in enumerate(phys_fields):
            rem_name = f.remote_name or f.slug or f.id.strip("[]")
            ext_cols.append(ColumnBindingIR(key=f.id, table_target="Extract", remote_name=rem_name))
            ext_records.append(
                _build_metadata_record(
                    field=f,
                    remote_name=rem_name,
                    parent_name="[Extract]",
                    ordinal=ordinal,
                )
            )
        ir.extract.cols = ext_cols
        ir.extract.metadata_records = ext_records
    else:
        # Multi-table Hyper extract: each logical object has [Extract].[<object_id>]
        children = [
            RelationIR(type="table", name=obj.id, table=f"[Extract].[{obj.id}]")
            for obj in ir.object_graph.objects
        ]
        ir.extract.relation = RelationIR(type="collection", name="collection", children=children)
        first_obj_id = ir.object_graph.objects[0].id
        ext_cols = []
        ext_records = []
        for ordinal, f in enumerate(phys_fields):
            rem_name = f.remote_name or f.slug or f.id.strip("[]")
            obj_target = f.table_id or f.table_slug or first_obj_id
            ext_cols.append(ColumnBindingIR(key=f.id, table_target=obj_target, remote_name=rem_name))
            ext_records.append(
                _build_metadata_record(
                    field=f,
                    remote_name=rem_name,
                    parent_name=f"[{obj_target}]",
                    ordinal=ordinal,
                    object_id=f"[{obj_target}]",
                )
            )
        ir.extract.cols = ext_cols
        ir.extract.metadata_records = ext_records


def _normalize_manifest(ir: TableauDataSourceIR) -> None:
    """Ensure <document-format-change-manifest> defaults are populated."""
    if not ir.change_manifest:
        ir.change_manifest = list(DEFAULT_MANIFEST_TAGS)
