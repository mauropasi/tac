"""YAML DSL -> Tableau Semantic IR Parser (`dsl_to_ir`).

Translates validated `tac.schema.DataSource` models (or raw YAML dictionaries,
which are normalized through `DataSource` first) into `TableauDataSourceIR` and
runs `enforce_engine_invariants` so `tac.schema` remains the single source of
truth for YAML defaults, type synonyms, and field aliases.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Union

from ...utils.naming import slugify
from ...dsl.schema import (
    Calculation,
    CategoricalFilter,
    FilterItem,
    FormulaFilter,
    Group,
    Hierarchy,
    Parameter,
    RangeFilter,
    Set,
    Column,
    Connection,
    DataSource,
    DateOptions,
    Extract,
    Model,
    Table,
    Relationship,
)
from ...ir.schema import (
    ConnectionIR,
    ExtractIR,
    ExtractRefreshIR,
    FieldIR,
    FilterIR,
    FolderIR,
    GroupIR,
    HierarchyIR,
    LogicalObjectIR,
    ObjectGraphIR,
    ParameterIR,
    RelationIR,
    RelationshipIR,
    SetIR,
    DataSourceIR,
    TableauDataSourceIR,
)
from ...ir.rules import enforce_engine_invariants


def _val(v: Any) -> str:
    """Extract the underlying string value from `(str, Enum)` or primitive values."""
    return v.value if isinstance(v, Enum) else str(v)


def dsl_to_ir(ds: Union[DataSource, Dict[str, Any]]) -> TableauDataSourceIR:
    """Convert a `DataSource` schema model (or YAML dict) into an invariant-enforced `TableauDataSourceIR`."""
    model = ds if isinstance(ds, DataSource) else DataSource.model_validate(ds)

    caption_val = model.caption
    xml_name = str(
        model.id
        or model.name
        or slugify(str(caption_val) if caption_val else "datasource")
    )
    logical_name = str(model.name or slugify(str(caption_val or xml_name or "datasource")))

    from ...ir.rules import build_named_connection_ir

    named_connections = []
    conn_id_map: Dict[str, str] = {}
    live_conn = None
    for c_slug, c_obj in model.connections.items():
        c_ir = _parse_connection_dsl(c_obj)
        if c_ir is None:
            continue
        if live_conn is None:
            live_conn = c_ir
        nc = build_named_connection_ir(c_ir, logical_name, str(c_slug))
        named_connections.append(nc)
        conn_id_map[str(c_slug)] = nc.name

    default_conn_slug = next(iter(model.connections.keys()), None) if len(model.connections) == 1 else None
    extract_ir = _parse_extract_dsl(model.extract)

    live_relation, object_graph_ir = _parse_topology_dsl(
        model.models,
        model.tables,
        model.relationships,
        conn_id_map=conn_id_map,
        default_conn_slug=default_conn_slug,
    )
    fields = _parse_columns_dsl(model.tables, model.columns, model.models) + _parse_calculations_dsl(model.calculations)
    parameters = _parse_parameters_dsl(model.parameters)
    groups = _parse_groups_dsl(model.groups)
    sets = _parse_sets_dsl(model.sets)
    hierarchies = _parse_hierarchies_dsl(model.hierarchies)
    folders = [FolderIR(name=f_name) for f_name in model.folders if f_name]
    filters = _parse_filters_dsl(model.filters)
    date_options = _parse_date_options_dsl(model.date_options)

    ir = TableauDataSourceIR(
        name=logical_name,
        xml_name=xml_name,
        caption=str(caption_val) if caption_val is not None else None,
        version=str(model.version) if model.version is not None else None,
        live_connection=live_conn,
        named_connections=named_connections,
        live_relation=live_relation,
        extract=extract_ir,
        object_graph=object_graph_ir,
        fields=fields,
        parameters=parameters,
        groups=groups,
        sets=sets,
        hierarchies=hierarchies,
        folders=folders,
        filters=filters,
        date_options=date_options,
    )

    enforce_engine_invariants(ir)
    return ir


def _parse_connection_dsl(conn: Optional[Connection]) -> Optional[ConnectionIR]:
    """Translate `Connection` into `ConnectionIR`."""
    if conn is None:
        return None

    conn_type = str(conn.type or "hyper")
    if conn_type == "excel":
        conn_type = "excel-direct"
    elif conn_type in ("text", "csv", "flatfile"):
        conn_type = "textscan"
    elif conn_type in ("googledrive", "google-drive", "google_drive"):
        conn_type = "cloudfile:googledrive-excel-direct"

    return ConnectionIR(
        class_type=conn_type,
        server=conn.server,
        port=conn.port,
        database=conn.database,
        schema_name=conn.schema_name,
        warehouse=conn.warehouse,
        username=conn.username,
        authentication=conn.authentication,
        initial_sql=conn.initial_sql,
        file_id=str(conn.file_id) if conn.file_id else None,
        filename=conn.filename,
        sheet=str(conn.sheet) if conn.sheet else None,
        directory=conn.directory,
        path=conn.path,
        custom_attributes=dict(conn.custom_attributes),
    )


def _parse_extract_dsl(ext: Optional[Extract]) -> Optional[ExtractIR]:
    """Translate `Extract` into `ExtractIR`."""
    if ext is None:
        return None

    ref_ir: Optional[ExtractRefreshIR] = None
    if ext.refresh is not None:
        ref_ir = ExtractRefreshIR(
            refresh_type=str(ext.refresh.type),
            increment_key=str(ext.refresh.increment_key) if ext.refresh.increment_key else None,
        )
    return ExtractIR(
        enabled=bool(ext.enabled),
        object_id="Migrated Data" if ext.storage == "physical" else "",
        dbname=str(ext.database or ""),
        units=str(ext.units) if ext.units is not None else "records",
        count=str(ext.count) if ext.count is not None else "-1",
        refresh=ref_ir,
        filters=_parse_filters_dsl(ext.filters) if ext.filters else [],
    )


def _build_table_relation_ir(
    t_slug: str,
    tbl: Model,
    models_map: Optional[Dict[str, Model]] = None,
    visiting: Optional[set] = None,
    conn_id_map: Optional[Dict[str, str]] = None,
    default_conn_slug: Optional[str] = None,
) -> RelationIR:
    """Convert a `Model` schema object into `RelationIR`, resolving composable model slugs."""
    visiting = visiting or set()
    if t_slug in visiting:
        raise ValueError(f"Circular model reference detected involving '{t_slug}'.")
    visiting = visiting | {t_slug}

    if tbl.type == "union" or tbl.models:
        models_map = models_map or {}
        children = []
        for sub_slug in tbl.models:
            if sub_slug not in models_map:
                raise ValueError(f"Union model '{t_slug}' references unknown model '{sub_slug}'.")
            children.append(
                _build_table_relation_ir(
                    sub_slug, models_map[sub_slug], models_map, visiting, conn_id_map, default_conn_slug
                )
            )
        return RelationIR(type="union", name=t_slug, children=children)

    def _leaf_table_name(rel_node: RelationIR, fallback: str) -> str:
        cur = rel_node
        while cur.type == "join" and cur.left is not None:
            cur = cur.left
        return cur.table_name or fallback

    if tbl.type in ("inner_join", "left_join", "right_join", "full_join") or (
        tbl.left is not None and tbl.right is not None
    ):
        models_map = models_map or {}
        if not isinstance(tbl.left, str) or tbl.left not in models_map:
            raise ValueError(f"Model '{t_slug}' references unknown left model '{tbl.left}'.")
        if not isinstance(tbl.right, str) or tbl.right not in models_map:
            raise ValueError(f"Model '{t_slug}' references unknown right model '{tbl.right}'.")

        left_rel = _build_table_relation_ir(
            tbl.left, models_map[tbl.left], models_map, visiting, conn_id_map, default_conn_slug
        )
        left_tbl = _leaf_table_name(left_rel, tbl.left)
        right_rel = _build_table_relation_ir(
            tbl.right, models_map[tbl.right], models_map, visiting, conn_id_map, default_conn_slug
        )
        right_tbl = _leaf_table_name(right_rel, tbl.right)

        left_field = str(tbl.on_left or tbl.using or "").strip('"').strip("'")
        if left_field and "." not in left_field:
            left_field = f"[{left_tbl}].[{left_field.strip('[]')}]"
        elif left_field and not left_field.startswith("["):
            left_field = f"[{left_field}]"

        right_field = str(tbl.on_right or tbl.using or "").strip('"').strip("'")
        if right_field and "." not in right_field:
            right_field = f"[{right_tbl}].[{right_field.strip('[]')}]"
        elif right_field and not right_field.startswith("["):
            right_field = f"[{right_field}]"

        join_kind = tbl.type.replace("_join", "") if tbl.type.endswith("_join") else "inner"
        return RelationIR(
            type="join",
            name=t_slug,
            join_type=join_kind,
            operator=str(tbl.operator),
            on_left=left_field,
            on_right=right_field,
            left=left_rel,
            right=right_rel,
        )

    resolved_conn_id = None
    if conn_id_map:
        c_key = tbl.connection or default_conn_slug
        if c_key and c_key in conn_id_map:
            resolved_conn_id = conn_id_map[c_key]

    if tbl.type == "custom_sql" or tbl.query is not None:
        return RelationIR(type="text", name=t_slug, query=tbl.query, connection=resolved_conn_id)

    t_name = str(tbl.table_name or t_slug).strip("[]")
    s_name = tbl.schema_name
    table_ref = f"[{s_name}].[{t_name}]" if s_name else f"[{t_name}]"
    return RelationIR(
        type="table",
        name=t_slug,
        schema_name=s_name,
        table_name=t_name,
        table=table_ref,
        connection=resolved_conn_id,
    )


def _parse_topology_dsl(
    models_map: Dict[str, Model],
    tables_map: Dict[str, Table],
    rels_list: List[Relationship],
    conn_id_map: Optional[Dict[str, str]] = None,
    default_conn_slug: Optional[str] = None,
) -> Tuple[Optional[RelationIR], Optional[ObjectGraphIR]]:
    """Translate `models`, `tables`, and `relationships` into `live_relation` and `ObjectGraphIR`."""
    if tables_map:
        root_entries: Dict[str, Tuple[Model, Optional[str], Optional[str]]] = {}
        for t_slug, t_bind in tables_map.items():
            m_ref = t_bind.model or t_slug
            if m_ref not in models_map:
                raise ValueError(f"Table '{t_slug}' references unknown model '{m_ref}'.")
            root_entries[t_slug] = (models_map[m_ref], t_bind.id, t_bind.label)
    else:
        consumed: set = set()
        for m in models_map.values():
            if m.left:
                consumed.add(m.left)
            if m.right:
                consumed.add(m.right)
            for sub in m.models:
                consumed.add(sub)
        root_entries = {
            s: (m, None, None) for s, m in models_map.items() if s not in consumed
        } or {s: (m, None, None) for s, m in models_map.items()}

    live_relation: Optional[RelationIR] = None
    if len(root_entries) == 1:
        first_slug, (first_m, _, _) = next(iter(root_entries.items()))
        live_relation = _build_table_relation_ir(
            first_slug, first_m, models_map, None, conn_id_map, default_conn_slug
        )
    elif len(root_entries) > 1:
        children = [
            _build_table_relation_ir(ts, m, models_map, None, conn_id_map, default_conn_slug)
            for ts, (m, _, _) in root_entries.items()
        ]
        live_relation = RelationIR(type="collection", name="collection", children=children)

    object_graph_ir: Optional[ObjectGraphIR] = None
    if len(root_entries) > 1 or rels_list or any(tid is not None for _, (_, tid, _) in root_entries.items()):
        objects = [
            LogicalObjectIR(
                id=str(tid or ts),
                caption=str(tlbl or ts.replace("_", " ").title()),
                relation=_build_table_relation_ir(
                    ts, m, models_map, None, conn_id_map, default_conn_slug
                ),
                slug=ts,
            )
            for ts, (m, tid, tlbl) in root_entries.items()
        ]
        relationships: List[RelationshipIR] = []
        for r in rels_list:
            left_entry = root_entries.get(r.left_table)
            right_entry = root_entries.get(r.right_table)
            left_obj_id = str((left_entry[1] if left_entry else None) or r.left_table)
            right_obj_id = str((right_entry[1] if right_entry else None) or r.right_table)
            relationships.append(
                RelationshipIR(
                    left_object_id=left_obj_id,
                    right_object_id=right_obj_id,
                    on_left=str(r.on_left),
                    on_right=str(r.on_right),
                    operator=str(r.operator),
                    cardinality=_val(r.cardinality),
                    referential_integrity=_val(r.referential_integrity),
                    left_table_slug=r.left_table,
                    right_table_slug=r.right_table,
                )
            )
        object_graph_ir = ObjectGraphIR(objects=objects, relationships=relationships)

    return live_relation, object_graph_ir


def _parse_columns_dsl(
    tables_map: Dict[str, Table],
    columns_map: Dict[str, Column],
    models_map: Optional[Dict[str, Model]] = None,
) -> List[FieldIR]:
    """Translate flat `DataSource.columns` into physical `FieldIR` instances."""
    if len(tables_map) == 1:
        default_t_slug = next(iter(tables_map.keys()))
    elif models_map and len(models_map) == 1:
        default_t_slug = next(iter(models_map.keys()))
    elif tables_map:
        default_t_slug = next(iter(tables_map.keys()))
    elif models_map:
        default_t_slug = next(iter(models_map.keys()))
    else:
        default_t_slug = "main"

    fields: List[FieldIR] = []
    for c_slug, col in columns_map.items():
        t_slug = str(col.table or default_t_slug)
        t_spec = tables_map.get(t_slug)
        tbl_id = str((t_spec.id if t_spec else None) or t_slug)
        rem_name = str(col.remote_name) if col.remote_name else None
        id_explicit = False
        if col.id:
            raw_id = str(col.id)
            field_id = raw_id if raw_id.startswith("[") else f"[{raw_id}]"
            id_explicit = True
        elif rem_name:
            field_id = rem_name if rem_name.startswith("[") else f"[{rem_name}]"
        else:
            field_id = f"[{c_slug}]"

        if "__tableau_internal_object_id__" in field_id:
            continue

        fields.append(
            FieldIR(
                id=field_id,
                slug=c_slug,
                caption=str(col.label) if col.label else None,
                datatype=_val(col.data_type),
                role=_val(col.role),
                type=_val(col.type),
                is_calculation=False,
                id_explicit=id_explicit,
                aggregation=_val(col.aggregation) if col.aggregation is not None else None,
                default_format=str(col.format) if col.format is not None else None,
                semantic_role=_val(col.geographic_role) if col.geographic_role is not None else None,
                hidden=bool(col.hidden),
                folder=str(col.folder) if col.folder else None,
                aliases={str(k): str(v) for k, v in col.aliases.items()},
                remote_name=rem_name,
                table_slug=t_slug,
                table_id=tbl_id,
            )
        )
    return fields


def _parse_calculations_dsl(calcs_map: Dict[str, Calculation]) -> List[FieldIR]:
    """Translate `DataSource.calculations` into calculation `FieldIR` instances."""
    fields: List[FieldIR] = []
    for calc_slug, calc in calcs_map.items():
        if calc.id:
            raw_cid = str(calc.id)
            c_id = raw_cid if raw_cid.startswith("[") else f"[{raw_cid}]"
        else:
            c_id = f"[Calculation_{calc_slug}]"

        calc_cls = str(calc.class_ or "tableau")
        bins_clean = (
            {str(bk): [str(m) for m in bm] for bk, bm in calc.bins.items()}
            if calc.bins
            else {}
        )
        fields.append(
            FieldIR(
                id=c_id,
                slug=calc_slug,
                caption=str(calc.label) if calc.label is not None else None,
                datatype=_val(calc.data_type),
                role=_val(calc.role),
                type=_val(calc.type),
                is_calculation=True,
                id_explicit=bool(calc.id),
                formula=str(calc.formula) if calc.formula else None,
                calc_class=calc_cls,
                aggregation=_val(calc.aggregation) if calc.aggregation is not None else None,
                default_format=str(calc.format) if calc.format is not None else None,
                semantic_role=_val(calc.geographic_role) if calc.geographic_role is not None else None,
                hidden=bool(calc.hidden),
                folder=str(calc.folder) if calc.folder else None,
                aliases={str(ak): str(av) for ak, av in calc.aliases.items()} if calc.aliases else {},
                bins=bins_clean,
                column_ref=str(calc.column) if calc.column is not None else None,
                size_parameter=str(calc.size_parameter) if calc.size_parameter is not None else None,
                new_bin=bool(calc.new_bin is True or calc_cls == "categorical-bin"),
                decimals=str(calc.decimals) if calc.decimals is not None else None,
                peg=str(calc.peg) if calc.peg is not None else None,
            )
        )
    return fields


def _parse_parameters_dsl(params_map: Dict[str, Parameter]) -> List[ParameterIR]:
    """Translate `DataSource.parameters` into `ParameterIR` instances."""
    parameters: List[ParameterIR] = []
    for p_slug, param in params_map.items():
        raw_pid = param.id or (f"[{p_slug}]" if not p_slug.startswith("[") else p_slug)
        p_id = str(raw_pid) if str(raw_pid).startswith("[") else f"[{raw_pid}]"
        p_caption = str(param.label or p_id.strip("[]"))
        dt = _val(param.data_type)
        v_type = "quantitative" if dt in ("real", "integer") else "nominal"

        parameters.append(
            ParameterIR(
                id=p_id,
                caption=p_caption,
                slug=p_slug,
                id_explicit=bool(param.id),
                datatype=dt,
                role="measure",
                type=v_type,
                value=param.value,
                formula=str(param.formula) if param.formula else None,
                default_format=str(param.format) if param.format is not None else None,
                domain_type=_val(param.domain_type) if param.domain_type is not None else None,
                range_min=param.range.min if param.range else None,
                range_max=param.range.max if param.range else None,
                range_granularity=param.range.granularity if param.range else None,
                allowable_values=list(param.allowable_values) if param.allowable_values is not None else None,
                aliases={str(k): str(v) for k, v in (param.aliases or {}).items()},
            )
        )
    return parameters


def _parse_groups_dsl(groups_map: Dict[str, Group]) -> List[GroupIR]:
    """Translate `DataSource.groups` into `GroupIR` instances."""
    groups: List[GroupIR] = []
    for g_slug, grp in groups_map.items():
        g_caption = str(grp.label or g_slug.replace("_", " ").title())
        raw_gid = str(grp.id or f"[{g_slug}]")
        g_id = raw_gid if raw_gid.startswith("[") else f"[{raw_gid}]"
        buckets = {str(bk): list(bm) for bk, bm in grp.groups.items()}
        groups.append(
            GroupIR(
                id=g_id,
                caption=g_caption,
                field_id=str(grp.field),
                buckets=buckets,
                other_bucket=str(grp.other) if grp.other else None,
                slug=g_slug,
            )
        )
    return groups


def _parse_sets_dsl(sets_map: Dict[str, Set]) -> List[SetIR]:
    """Translate `DataSource.sets` into `SetIR` instances."""
    sets: List[SetIR] = []
    for s_slug, s_obj in sets_map.items():
        raw_sid = s_obj.id or (f"[{s_obj.label}]" if s_obj.label else f"[{s_slug}]")
        s_id = str(raw_sid) if str(raw_sid).startswith("[") else f"[{raw_sid}]"
        s_caption = str(s_obj.label) if s_obj.label else ("" if s_obj.id else s_slug.replace("_", " ").title())
        sets.append(
            SetIR(
                id=s_id,
                caption=s_caption,
                field_id=str(s_obj.field),
                formula=str(s_obj.formula) if s_obj.formula else None,
                members=list(s_obj.members or []),
                slug=s_slug,
                id_explicit=bool(s_obj.id),
            )
        )
    return sets


def _parse_hierarchies_dsl(h_map: Dict[str, Hierarchy]) -> List[HierarchyIR]:
    """Translate `DataSource.hierarchies` into `HierarchyIR` instances."""
    return [
        HierarchyIR(
            name=str(h.label or h_slug.replace("_", " ").title()),
            levels=[str(lvl) for lvl in h.levels],
            slug=h_slug,
        )
        for h_slug, h in h_map.items()
    ]


def _parse_filters_dsl(flt_map: Dict[str, FilterItem]) -> List[FilterIR]:
    """Translate `DataSource.filters` into `FilterIR` instances."""
    filters: List[FilterIR] = []
    for flt_slug, flt in flt_map.items():
        if isinstance(flt, RangeFilter):
            filters.append(
                FilterIR(
                    field_id=flt.field,
                    filter_class="quantitative",
                    range_min=flt.range.min,
                    range_max=flt.range.max,
                    slug=flt_slug,
                )
            )
        elif isinstance(flt, CategoricalFilter):
            filters.append(
                FilterIR(
                    field_id=flt.field,
                    filter_class="categorical",
                    formula=str(flt.formula) if flt.formula else None,
                    behavior=_val(flt.behavior),
                    values=list(flt.values),
                    slug=flt_slug,
                )
            )
        elif isinstance(flt, FormulaFilter):
            filters.append(
                FilterIR(
                    field_id=str(flt.field or ""),
                    filter_class="categorical",
                    formula=str(flt.formula),
                    behavior="include",
                    values=None,
                    slug=flt_slug,
                )
            )
    return filters


def _parse_date_options_dsl(date_opts: Optional[DateOptions]) -> Dict[str, str]:
    """Translate `DateOptions` into XML-ready attribute names."""
    if date_opts is None:
        return {}
    out: Dict[str, str] = {}
    if date_opts.fiscal_year_start is not None:
        out["fiscal-year-start"] = _val(date_opts.fiscal_year_start)
    if date_opts.start_of_week is not None:
        out["start-of-week"] = _val(date_opts.start_of_week)
    return out
