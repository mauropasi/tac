"""Tableau Semantic IR -> YAML DSL Emitter (`ir_to_dsl`).

Converts `TableauDataSourceIR` models into clean, human-authored YAML DSL
dictionaries, rewriting internal Tableau identifiers into stable slugs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ...utils.naming import (
    slugify,
    calc_slugify,
    resolve_formula_references,
    normalize_geographic_role_to_slug,
    normalize_aggregation_to_slug,
)
from ...ir.schema import (
    DataSourceIR,
    TableauDataSourceIR,
    RelationIR,
    FieldIR,
)


def ir_to_dsl(
    ir: TableauDataSourceIR,
    preserve_ids: bool = False,
    workbook_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Convert a TableauDataSourceIR into a clean, human-authored YAML DSL dictionary."""
    data: Dict[str, Any] = {
        "name": ir.name,
        "version": ir.version or "18.1",
    }
    if ir.xml_name and (preserve_ids or ir.xml_name != ir.name):
        data["id"] = ir.xml_name
    if ir.caption:
        data["caption"] = ir.caption

    field_folder_map = _emit_folders_and_date_options_dsl(ir, data)
    cols_mapping, nc_name_to_slug = _emit_connection_dsl(ir, data)
    tables_dict, obj_id_to_slug = _emit_topology_dsl(ir, data, nc_name_to_slug)

    columns, calculations, raw_to_slug = _emit_fields_dsl(
        ir, cols_mapping, obj_id_to_slug, field_folder_map, preserve_ids, list(tables_dict.keys())
    )
    _enrich_columns_from_metadata_dsl(ir, columns, calculations, obj_id_to_slug, raw_to_slug)
    parameters = _emit_parameters_dsl(
        ir, calculations, raw_to_slug, preserve_ids, workbook_params
    )
    groups_out, sets_out = _emit_groups_and_sets_dsl(ir, raw_to_slug)

    _assign_columns_to_tables_dsl(columns, tables_dict, data)
    _rewrite_calculation_formulas_dsl(calculations, raw_to_slug)

    if calculations:
        data["calculations"] = calculations
    if parameters:
        data["parameters"] = parameters
    if sets_out:
        data["sets"] = sets_out
    if groups_out:
        data["groups"] = groups_out

    _emit_filters_dsl(ir, data, raw_to_slug)
    _emit_hierarchies_dsl(ir, data, raw_to_slug)
    _emit_extract_dsl(ir, data, raw_to_slug)

    return data


def _emit_folders_and_date_options_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
) -> Dict[str, str]:
    """Emit `folders` and `date_options` and return a field_id -> folder_name map."""
    field_folder_map: Dict[str, str] = {}
    if ir.folders:
        data["folders"] = [fld.name for fld in ir.folders if fld.name]
        for fld in ir.folders:
            for item_name in fld.fields:
                field_folder_map[item_name] = fld.name

    if ir.date_options:
        data["date_options"] = {k.replace("-", "_"): v for k, v in ir.date_options.items()}

    return field_folder_map


def _normalize_connector_type_dsl(raw_type: Optional[str], conn_type_hint: Optional[str] = None) -> str:
    c_type = raw_type or "generic"
    if c_type == "excel":
        return "excel-direct"
    if c_type in ("text", "csv"):
        return "textscan"
    if c_type == "cloudfile:googledrive-excel-direct" or conn_type_hint == "googledrive":
        return "googledrive"
    return c_type


def _emit_connection_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Emit `connections` DSL block and return `(cols_mapping, nc_name_to_slug)`."""
    connections_out: Dict[str, Any] = {}
    nc_name_to_slug: Dict[str, str] = {}

    live_ncs = [nc for nc in ir.named_connections if nc.name != "hyper.extract"]
    if live_ncs:
        for nc in live_ncs:
            attrs = nc.attributes or {}
            c_type = _normalize_connector_type_dsl(nc.class_type, attrs.get("connection-type"))
            if len(live_ncs) == 1 and nc.name.endswith(".main"):
                base_slug = "main"
            else:
                suffix = nc.name.split(".", 1)[1] if "." in nc.name else nc.name
                base_slug = slugify(suffix or nc.caption or c_type) or "main"
            c_slug = base_slug
            idx = 2
            while c_slug in connections_out:
                c_slug = f"{base_slug}_{idx}"
                idx += 1
            nc_name_to_slug[nc.name] = c_slug

            c_dict: Dict[str, Any] = {
                "type": c_type,
                "server": attrs.get("server"),
                "database": attrs.get("dbname"),
                "schema": attrs.get("schema"),
                "warehouse": attrs.get("warehouse"),
                "username": attrs.get("username"),
                "initial_sql": attrs.get("initial-sql"),
                "file_id": attrs.get("cloudFileId") or attrs.get("file-id") or attrs.get("googleSheetId"),
                "filename": attrs.get("cloudFileName") or attrs.get("filename"),
            }
            if attrs.get("port"):
                try:
                    c_dict["port"] = int(attrs["port"])
                except ValueError:
                    pass
            connections_out[c_slug] = {k: v for k, v in c_dict.items() if v is not None and v != ""}
        data["connections"] = connections_out
    elif ir.live_connection:
        conn = ir.live_connection
        c_type = _normalize_connector_type_dsl(conn.class_type, conn.connection_type)
        if conn.has_named_connections:
            c_dict = {
                "type": c_type,
                "server": conn.server,
                "database": conn.database,
                "schema": conn.schema_name,
                "warehouse": conn.warehouse,
                "username": conn.username,
                "initial_sql": conn.initial_sql,
                "file_id": conn.file_id,
                "filename": conn.filename,
            }
            connections_out["main"] = {k: v for k, v in c_dict.items() if v is not None and v != ""}
        else:
            c_dict = {
                "type": c_type,
                "server": conn.server,
                "database": conn.database,
                "username": conn.username,
                "initial_sql": conn.initial_sql,
            }
            connections_out["main"] = {k: v for k, v in c_dict.items() if v is not None}
        data["connections"] = connections_out

    return {cb.key: cb.value for cb in ir.cols_mapping}, nc_name_to_slug


def _relation_ir_to_ps_dict(rel: RelationIR) -> Dict[str, Any]:
    """Convert `RelationIR` into the physical structure dict used by YAML table specs."""
    if rel.type == "join":
        left_ps = _relation_ir_to_ps_dict(rel.left) if rel.left else {}
        right_ps = _relation_ir_to_ps_dict(rel.right) if rel.right else {}
        raw_left = rel.on_left or ""
        raw_right = rel.on_right or ""
        left_parts = [p.strip("[]").strip('"') for p in raw_left.split(".") if p]
        right_parts = [p.strip("[]").strip('"') for p in raw_right.split(".") if p]
        on_left = left_parts[-1] if left_parts else raw_left.strip("[]").strip('"')
        on_right = right_parts[-1] if right_parts else raw_right.strip("[]").strip('"')
        return {
            "type": "join",
            "join_type": rel.join_type or "inner",
            "operator": rel.operator or "=",
            "on_left": on_left,
            "on_right": on_right,
            "left": left_ps,
            "right": right_ps,
        }
    if rel.type in ("text", "custom_sql"):
        return {
            "type": "custom_sql",
            "query": (rel.query or "").strip(),
        }
    tbl_raw = rel.table or ""
    parts = [p.strip("[]") for p in tbl_raw.split(".") if p]
    tbl_name = parts[-1] if parts else (rel.table_name or rel.name or "")
    schema_name = parts[-2] if len(parts) >= 2 else rel.schema_name
    res: Dict[str, Any] = {
        "type": "table",
        "table_name": tbl_name,
    }
    if schema_name:
        res["schema"] = schema_name
    return res


def _flatten_relation_to_models(
    rel: RelationIR,
    root_slug: str,
    models_dict: Dict[str, Any],
    nc_name_to_slug: Optional[Dict[str, str]] = None,
    emit_conn: bool = False,
) -> str:
    """Flatten a `RelationIR` tree into pure physical `models_dict` entries and return the root model slug."""
    step_counter = [0]

    def _next_unique_slug(base: str, reserved: Optional[str] = None) -> str:
        s = base or "model"
        if s not in models_dict and s != reserved:
            return s
        idx = 2
        while f"{s}_{idx}" in models_dict or f"{s}_{idx}" == reserved:
            idx += 1
        return f"{s}_{idx}"

    def _walk(node: RelationIR, is_root: bool = False) -> str:
        reserved = root_slug if not is_root and rel.type == "join" else None
        if node.type == "join":
            left_slug = _walk(node.left, is_root=False) if node.left else _next_unique_slug("left", reserved)
            right_slug = _walk(node.right, is_root=False) if node.right else _next_unique_slug("right", reserved)
            if is_root:
                slug = root_slug if root_slug not in models_dict else _next_unique_slug(root_slug)
            else:
                step_counter[0] += 1
                slug = _next_unique_slug(f"{root_slug}_step_{step_counter[0]}", reserved)
            raw_left = node.on_left or ""
            raw_right = node.on_right or ""
            left_parts = [p.strip("[]").strip('"') for p in raw_left.split(".") if p]
            right_parts = [p.strip("[]").strip('"') for p in raw_right.split(".") if p]
            on_left = left_parts[-1] if left_parts else raw_left.strip("[]").strip('"')
            on_right = right_parts[-1] if right_parts else raw_right.strip("[]").strip('"')
            join_kind = f"{node.join_type or 'inner'}_join"
            entry: Dict[str, Any] = {
                "type": join_kind,
                "left": left_slug,
                "right": right_slug,
            }
            if on_left and on_left == on_right:
                entry["using"] = on_left
            else:
                entry["on_left"] = on_left
                entry["on_right"] = on_right
            if node.operator and node.operator != "=":
                entry["operator"] = node.operator
            models_dict[slug] = entry
            return slug

        if node.type == "union":
            child_slugs = [_walk(c, is_root=False) for c in node.children]
            slug = root_slug if is_root and root_slug not in models_dict else _next_unique_slug(root_slug)
            models_dict[slug] = {"type": "union", "models": child_slugs}
            return slug

        ps = _relation_ir_to_ps_dict(node)
        if is_root:
            slug = root_slug if root_slug not in models_dict else _next_unique_slug(root_slug)
        else:
            leaf_base = slugify(ps.get("table_name") or node.name or "table")
            slug = _next_unique_slug(leaf_base, reserved)

        conn_slug = nc_name_to_slug.get(node.connection) if (emit_conn and nc_name_to_slug and node.connection) else None
        if ps.get("type") == "custom_sql":
            m_entry = {"type": "custom_sql", "query": ps.get("query", "")}
            if conn_slug:
                m_entry["connection"] = conn_slug
            models_dict[slug] = m_entry
        else:
            m_entry: Dict[str, Any] = {
                "type": "source_table",
                "table_name": ps.get("table_name") or node.name or slug,
            }
            if conn_slug:
                m_entry["connection"] = conn_slug
            if ps.get("schema"):
                m_entry["schema"] = ps["schema"]
            models_dict[slug] = m_entry
        return slug

    return _walk(rel, is_root=True)


def _emit_topology_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
    nc_name_to_slug: Optional[Dict[str, str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Emit `tables`, `relationships`, and `models`, returning `(tables_dict, obj_id_to_slug)`."""
    tables_dict: Dict[str, Any] = {}
    models_dict: Dict[str, Any] = {}
    obj_id_to_slug: Dict[str, str] = {}
    emit_conn = len(data.get("connections") or {}) > 1

    def _register_root(rel: RelationIR, t_slug: str, obj_id: Optional[str] = None, label: Optional[str] = None) -> None:
        m_slug = _flatten_relation_to_models(rel, t_slug, models_dict, nc_name_to_slug, emit_conn)
        t_entry: Dict[str, Any] = {"model": m_slug}
        if label:
            t_entry["label"] = label
        if obj_id:
            t_entry["id"] = obj_id
        tables_dict[t_slug] = t_entry

    if ir.object_graph:
        for obj in ir.object_graph.objects:
            obj_id = obj.id
            obj_caption = obj.caption
            table_slug = (
                slugify(obj_caption)
                if obj_caption
                else (slugify(obj_id) if obj_id else "table")
            )
            if obj_id:
                obj_id_to_slug[obj_id] = table_slug
                obj_id_to_slug[f"[{obj_id}]"] = table_slug
            if obj_caption:
                obj_id_to_slug[slugify(obj_caption)] = table_slug

            _register_root(obj.relation, table_slug, obj_id=obj_id or None, label=obj_caption or None)

        relationships_out: List[Dict[str, Any]] = []
        for r in ir.object_graph.relationships:
            left_tbl = obj_id_to_slug.get(r.left_object_id, slugify(r.left_object_id))
            right_tbl = obj_id_to_slug.get(r.right_object_id, slugify(r.right_object_id))
            left_parts = [p.strip("[]").strip('"') for p in (r.on_left or "").split(".") if p]
            right_parts = [p.strip("[]").strip('"') for p in (r.on_right or "").split(".") if p]
            on_left = left_parts[-1] if left_parts else (r.on_left or "").strip("[]").strip('"')
            on_right = right_parts[-1] if right_parts else (r.on_right or "").strip("[]").strip('"')
            rel_dict: Dict[str, Any] = {
                "left_table": left_tbl,
                "right_table": right_tbl,
            }
            if on_left and on_left == on_right:
                rel_dict["using"] = on_left
            else:
                rel_dict["on_left"] = on_left
                rel_dict["on_right"] = on_right
            if r.operator and r.operator != "=":
                rel_dict["operator"] = r.operator
            if r.cardinality and r.cardinality != "many_to_one":
                rel_dict["cardinality"] = r.cardinality
            if r.referential_integrity == "all":
                rel_dict["referential_integrity"] = "all"
            relationships_out.append(rel_dict)
        if relationships_out:
            data["relationships"] = relationships_out
    elif ir.live_relation:
        if ir.live_relation.type == "collection":
            for child_rel in ir.live_relation.children:
                c_name = child_rel.name or "table"
                t_slug = slugify(c_name)
                obj_id_to_slug[c_name] = t_slug
                obj_id_to_slug[f"[{c_name}]"] = t_slug
                _register_root(child_rel, t_slug, label=t_slug)
        else:
            rel_name = ir.live_relation.name or "main_table"
            t_slug = slugify(rel_name)
            obj_id_to_slug[rel_name] = t_slug
            obj_id_to_slug[f"[{rel_name}]"] = t_slug
            _register_root(ir.live_relation, t_slug, label=t_slug)

    if not tables_dict:
        default_slug = slugify(ir.caption or ir.xml_name or ir.name or "main")
        models_dict[default_slug] = {"type": "source_table", "table_name": default_slug}
        tables_dict[default_slug] = {"model": default_slug}
    data["tables"] = tables_dict
    data["models"] = models_dict
    return tables_dict, obj_id_to_slug


def _emit_calculation_field_dsl(
    f: FieldIR,
    calculations: Dict[str, Any],
    field_folder_map: Dict[str, str],
    preserve_ids: bool,
    columns: Optional[Dict[str, Any]] = None,
) -> None:
    """Convert a calculation `FieldIR` entry into `calculations[slug]`."""
    raw_name = f.id or ""
    caption = f.caption
    formula = (f.formula or "").strip()

    if preserve_ids:
        slug = calc_slugify(caption or raw_name.strip("[]"))
        calc_id: Optional[str] = raw_name
    elif raw_name == "[Number of Records]":
        slug = "number_of_records"
        calc_id = "[Number of Records]"
    elif caption:
        slug = calc_slugify(caption)
        calc_id = raw_name if raw_name != f"[Calculation_{slug}]" else None
    elif raw_name.startswith("[Calculation_"):
        inner = raw_name[1:-1][len("Calculation_"):]
        slug = calc_slugify(inner)
        calc_id = None if not inner.isdigit() else raw_name
    else:
        slug = calc_slugify(raw_name.strip("[]"))
        calc_id = raw_name

    base_slug = slug
    cnt = 2
    while slug in calculations or (columns and slug in columns):
        slug = f"{base_slug}_{cnt}"
        cnt += 1

    c_dict_calc: Dict[str, Any] = {
        "formula": formula,
        "role": f.role or "measure",
        "data_type": f.datatype or "real",
        "type": f.type or "quantitative",
    }
    calc_cls = f.calc_class or "tableau"
    if calc_cls != "tableau":
        c_dict_calc["class"] = calc_cls
        if f.column_ref:
            c_dict_calc["column"] = f.column_ref.strip("[]")
        if f.new_bin:
            c_dict_calc["new_bin"] = True
        if f.decimals is not None:
            c_dict_calc["decimals"] = f.decimals
        if f.peg is not None:
            c_dict_calc["peg"] = f.peg
        if f.size_parameter:
            c_dict_calc["size_parameter"] = f.size_parameter
        if f.bins:
            c_dict_calc["bins"] = dict(f.bins)
    if caption:
        c_dict_calc["label"] = caption
    if calc_id:
        c_dict_calc["id"] = calc_id
    folder_val = f.folder or field_folder_map.get(raw_name)
    if folder_val:
        c_dict_calc["folder"] = folder_val
    if f.hidden:
        c_dict_calc["hidden"] = True
    if f.aggregation:
        c_dict_calc["aggregation"] = normalize_aggregation_to_slug(f.aggregation)
    if f.default_format:
        c_dict_calc["format"] = f.default_format
    if f.semantic_role:
        c_dict_calc["geographic_role"] = normalize_geographic_role_to_slug(f.semantic_role)
    if f.aliases:
        c_dict_calc["aliases"] = dict(f.aliases)

    calculations[slug] = {k: v for k, v in c_dict_calc.items() if v is not None}


def _emit_physical_column_dsl(
    f: FieldIR,
    columns: Dict[str, Any],
    cols_mapping: Dict[str, str],
    obj_id_to_slug: Dict[str, str],
    field_folder_map: Dict[str, str],
    raw_to_slug: Dict[str, str],
) -> None:
    """Convert a physical column `FieldIR` entry into `columns[slug]`."""
    raw_name = f.id or ""
    caption = f.caption
    inner = raw_name.strip("[]")
    slug = slugify(caption or inner)
    base_slug = slug
    cnt = 2
    while slug in columns:
        slug = f"{base_slug}_{cnt}"
        cnt += 1

    c_dict_col: Dict[str, Any] = {
        "data_type": f.datatype or "string",
        "role": f.role or "dimension",
        "type": f.type or "nominal",
    }
    if caption:
        c_dict_col["label"] = caption

    mapped_val = cols_mapping.get(raw_name) or cols_mapping.get(f"[{slug}]")
    if mapped_val:
        parts = [p.strip("[]") for p in mapped_val.split(".")]
        if len(parts) >= 2:
            tbl_part, remote_col = parts[0], parts[1]
            tbl_part = obj_id_to_slug.get(tbl_part, slugify(tbl_part))
            if tbl_part:
                c_dict_col["_table"] = tbl_part
            if remote_col != slug:
                c_dict_col["remote_name"] = remote_col
        else:
            remote_col = parts[0]
            if remote_col != slug:
                c_dict_col["remote_name"] = remote_col
    elif inner != slug:
        c_dict_col["remote_name"] = inner

    if raw_name and raw_name != f"[{slug}]" and raw_name != f"[{c_dict_col.get('remote_name', slug)}]":
        c_dict_col["id"] = raw_name

    folder_val = f.folder or field_folder_map.get(raw_name)
    if folder_val:
        c_dict_col["folder"] = folder_val
    if f.hidden:
        c_dict_col["hidden"] = True
    if f.aggregation:
        c_dict_col["aggregation"] = normalize_aggregation_to_slug(f.aggregation)
    if f.default_format:
        c_dict_col["format"] = f.default_format
    if f.semantic_role:
        c_dict_col["geographic_role"] = normalize_geographic_role_to_slug(f.semantic_role)
    if f.aliases:
        c_dict_col["aliases"] = dict(f.aliases)

    columns[slug] = {k: v for k, v in c_dict_col.items() if v is not None}
    if inner:
        raw_to_slug[inner] = slug
        raw_to_slug[raw_name] = slug


def _emit_fields_dsl(
    ir: TableauDataSourceIR,
    cols_mapping: Dict[str, str],
    obj_id_to_slug: Dict[str, str],
    field_folder_map: Dict[str, str],
    preserve_ids: bool,
    table_order: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, str]]:
    """Emit physical `columns` and `calculations` dictionaries and build `raw_to_slug`."""
    columns: Dict[str, Any] = {}
    calculations: Dict[str, Any] = {}
    raw_to_slug: Dict[str, str] = {}

    tbl_rank = {t: idx for idx, t in enumerate(table_order or [])}
    first_tbl = table_order[0] if table_order else ""

    def _field_table_rank(f: FieldIR) -> int:
        raw_name = f.id or ""
        mapped_val = cols_mapping.get(raw_name)
        if mapped_val and "." in mapped_val:
            tbl_part = mapped_val.split(".", 1)[0].strip("[]")
            t_slug = obj_id_to_slug.get(tbl_part, slugify(tbl_part))
            return tbl_rank.get(t_slug, 0)
        return tbl_rank.get(first_tbl, 0)

    calc_fields = [
        f for f in ir.fields
        if not (f.datatype == "table" or "__tableau_internal_object_id__" in (f.id or "")) and f.is_calculation
    ]
    phys_fields = [
        f for f in ir.fields
        if not (f.datatype == "table" or "__tableau_internal_object_id__" in (f.id or "")) and not f.is_calculation
    ]
    phys_fields.sort(key=_field_table_rank)

    for f in phys_fields:
        _emit_physical_column_dsl(
            f, columns, cols_mapping, obj_id_to_slug, field_folder_map, raw_to_slug
        )
    for f in calc_fields:
        _emit_calculation_field_dsl(f, calculations, field_folder_map, preserve_ids, columns=columns)

    for slug, c_info in columns.items():
        raw_to_slug[slug] = slug
        if "id" in c_info:
            clean_cid = c_info["id"].strip("[]")
            raw_to_slug[clean_cid] = slug
            raw_to_slug[c_info["id"]] = slug
        if "remote_name" in c_info:
            if "id" in c_info:
                raw_to_slug.setdefault(c_info["remote_name"], slug)
                raw_to_slug.setdefault(f"[{c_info['remote_name']}]", slug)
            else:
                raw_to_slug[c_info["remote_name"]] = slug
                raw_to_slug[f"[{c_info['remote_name']}]"] = slug
        if "label" in c_info:
            raw_to_slug[c_info["label"]] = slug
            raw_to_slug[f"[{c_info['label']}]"] = slug
    for slug, calc_info in calculations.items():
        raw_to_slug[slug] = slug
        if "id" in calc_info:
            clean_id = calc_info["id"].strip("[]")
            raw_to_slug[clean_id] = slug
            raw_to_slug[calc_info["id"]] = slug
        if "label" in calc_info:
            raw_to_slug[calc_info["label"]] = slug
            raw_to_slug[f"[{calc_info['label']}]"] = slug

    return columns, calculations, raw_to_slug


def _enrich_columns_from_metadata_dsl(
    ir: TableauDataSourceIR,
    columns: Dict[str, Any],
    calculations: Dict[str, Any],
    obj_id_to_slug: Dict[str, str],
    raw_to_slug: Dict[str, str],
) -> None:
    """Enrich physical columns from `<metadata-records>` for unmodified DB columns lacking `<column>` tags."""
    for mr in ir.metadata_records:
        raw_loc = (mr.local_name or "").strip("[]")
        if not raw_loc:
            continue
        rem_name = mr.remote_name or raw_loc
        if "__tableau_internal_object_id__" in raw_loc or "__tableau_internal_object_id__" in rem_name:
            continue
        parent_tbl = (mr.parent_name or "").strip("[]") or None
        if parent_tbl:
            parent_tbl = obj_id_to_slug.get(parent_tbl, slugify(parent_tbl))
        loc_type = mr.local_type or "string"
        agg = mr.aggregation

        col_slug = raw_to_slug.get(raw_loc) or raw_to_slug.get(rem_name) or slugify(raw_loc)
        if col_slug in columns:
            if parent_tbl and "_table" not in columns[col_slug]:
                columns[col_slug]["_table"] = parent_tbl
        elif col_slug not in calculations:
            is_measure = loc_type in ("real", "integer") and agg == "Sum"
            c_dict_mr: Dict[str, Any] = {
                "data_type": loc_type,
                "role": "measure" if is_measure else "dimension",
                "type": "quantitative" if is_measure else "nominal",
                "remote_name": rem_name,
            }
            if parent_tbl:
                c_dict_mr["_table"] = parent_tbl
            columns[col_slug] = c_dict_mr
            raw_to_slug[raw_loc] = col_slug
            raw_to_slug[f"[{raw_loc}]"] = col_slug
            raw_to_slug[rem_name] = col_slug
            raw_to_slug[col_slug] = col_slug


def _emit_parameters_dsl(
    ir: TableauDataSourceIR,
    calculations: Dict[str, Any],
    raw_to_slug: Dict[str, str],
    preserve_ids: bool,
    workbook_params: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Emit local and referenced workbook `parameters` and register parameter slugs."""
    parameters: Dict[str, Any] = {}
    for p in ir.parameters:
        raw_id = p.id or ""
        p_slug = slugify(p.caption) if p.caption else slugify(raw_id.strip("[]"))
        base_slug = p_slug
        cnt = 2
        while p_slug in parameters:
            p_slug = f"{base_slug}_{cnt}"
            cnt += 1

        p_data: Dict[str, Any] = {"data_type": p.datatype}
        if p.caption:
            p_data["label"] = p.caption
        if preserve_ids or (raw_id and raw_id != f"[{p_slug}]"):
            p_data["id"] = raw_id
        if p.value is not None:
            p_data["value"] = p.value
        if p.default_format:
            p_data["format"] = p.default_format
        if p.domain_type and p.domain_type != "all":
            p_data["domain_type"] = p.domain_type
        if p.range_min is not None or p.range_max is not None or p.range_granularity is not None or p.range_extra:
            r_out: Dict[str, Any] = {}
            if p.range_granularity is not None:
                r_out["granularity"] = p.range_granularity
            if p.range_max is not None:
                r_out["max"] = p.range_max
            if p.range_min is not None:
                r_out["min"] = p.range_min
            r_out.update(p.range_extra)
            p_data["range"] = r_out
        if p.allowable_values:
            p_data["allowable_values"] = list(p.allowable_values)
        if p.aliases:
            p_data["aliases"] = dict(p.aliases)
        if p.formula:
            p_data["formula"] = p.formula

        parameters[p_slug] = p_data
        if raw_id:
            raw_to_slug[raw_id] = p_slug
            raw_to_slug[raw_id.strip("[]")] = p_slug
            raw_to_slug[f"[Parameters].{raw_id}"] = p_slug
            raw_to_slug[f"[Parameters].[{raw_id.strip('[]')}]"] = p_slug
        if p.caption:
            raw_to_slug[p.caption] = p_slug
            raw_to_slug[f"[{p.caption}]"] = p_slug
            raw_to_slug[f"[Parameters].[{p.caption}]"] = p_slug

    if workbook_params:
        for p_slug, p_info in workbook_params.items():
            p_id = p_info.get("id") or f"[{p_slug}]"
            p_lbl = p_info.get("label") or p_slug
            is_referenced = any(
                p_id in c_info.get("formula", "")
                or f"[Parameters].{p_id}" in c_info.get("formula", "")
                or p_lbl in c_info.get("formula", "")
                for c_info in calculations.values()
            )
            if is_referenced and p_slug not in parameters:
                parameters[p_slug] = dict(p_info)
                raw_to_slug[p_id] = p_slug
                raw_to_slug[p_id.strip("[]")] = p_slug
                raw_to_slug[f"[Parameters].{p_id}"] = p_slug
                raw_to_slug[f"[Parameters].[{p_id.strip('[]')}]"] = p_slug
                if p_lbl:
                    raw_to_slug[p_lbl] = p_slug
                    raw_to_slug[f"[{p_lbl}]"] = p_slug
                    raw_to_slug[f"[Parameters].[{p_lbl}]"] = p_slug

    return parameters


def _emit_groups_and_sets_dsl(
    ir: TableauDataSourceIR,
    raw_to_slug: Dict[str, str],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Emit `groups` and `sets` dictionaries and register their slugs."""
    groups_out: Dict[str, Any] = {}
    for g in ir.groups:
        g_name = g.id.strip("[]")
        slug = calc_slugify(g.caption or g_name)
        if g_name:
            raw_to_slug[g_name] = slug
            raw_to_slug[f"[{g_name}]"] = slug
        if g.caption:
            raw_to_slug[g.caption] = slug
            raw_to_slug[f"[{g.caption}]"] = slug
        if g.buckets:
            g_dict: Dict[str, Any] = {"groups": dict(g.buckets)}
            if g.caption:
                g_dict["label"] = g.caption
            if g.other_bucket:
                g_dict["other"] = g.other_bucket
            target_f = g.field_id.strip("[]")
            if target_f:
                g_dict["field"] = raw_to_slug.get(target_f, target_f)
            groups_out[slug] = g_dict

    sets_out: Dict[str, Any] = {}
    for s in ir.sets:
        s_name = s.id.strip("[]")
        slug = calc_slugify(s.caption or s_name)
        if s_name:
            raw_to_slug[s_name] = slug
            raw_to_slug[f"[{s_name}]"] = slug
        if s.caption:
            raw_to_slug[s.caption] = slug
            raw_to_slug[f"[{s.caption}]"] = slug
        target_f = s.field_id.strip("[]")
        s_dict: Dict[str, Any] = {
            "field": raw_to_slug.get(target_f, slugify(target_f) if target_f else ""),
        }
        if s.formula:
            s_dict["formula"] = resolve_formula_references(s.formula, raw_to_slug)
        else:
            s_dict["members"] = list(s.members)
        if s.caption:
            s_dict["label"] = s.caption
        if s.id:
            s_dict["id"] = s.id
        sets_out[slug] = s_dict

    return groups_out, sets_out


def _assign_columns_to_tables_dsl(
    columns: Dict[str, Any],
    tables_dict: Dict[str, Any],
    data: Dict[str, Any],
) -> None:
    """Attach `table` attribute on physical columns when multiple tables exist and emit flat `columns`."""
    first_tbl_slug = list(tables_dict.keys())[0]
    emit_tbl = len(tables_dict) > 1
    for col_slug, col_info in columns.items():
        tbl_target = col_info.pop("_table", None)
        if not tbl_target or tbl_target not in tables_dict:
            tbl_target = first_tbl_slug
        if emit_tbl:
            col_info["table"] = tbl_target
    if columns:
        data["columns"] = columns


def _rewrite_calculation_formulas_dsl(
    calculations: Dict[str, Any],
    raw_to_slug: Dict[str, str],
) -> None:
    """Rewrite internal `[Calculation_...]` / `[ID]` tokens in formulas to human slugs."""
    for calc_info in calculations.values():
        if "formula" in calc_info:
            calc_info["formula"] = resolve_formula_references(calc_info["formula"], raw_to_slug)


def _filters_to_dsl_dict(
    filters: List[Any],
    raw_to_slug: Dict[str, str],
) -> Dict[str, Any]:
    """Convert a list of `FilterIR` objects into a YAML `filters` mapping."""
    filters_out: Dict[str, Any] = {}
    for flt in filters:
        col_target = flt.field_id.strip("[]")
        if not col_target:
            continue
        lookup_key = col_target
        if lookup_key not in raw_to_slug and ":" in lookup_key:
            parts = lookup_key.split(":")
            if len(parts) >= 3:
                lookup_key = ":".join(parts[1:-1])
        resolved_field = raw_to_slug.get(lookup_key, lookup_key)
        flt_slug = calc_slugify(resolved_field)
        flt_dict_item: Dict[str, Any] = {"field": resolved_field}
        if flt.filter_class == "quantitative" or flt.range_min is not None or flt.range_max is not None:
            r_bounds: Dict[str, Any] = {}
            if flt.range_min is not None:
                r_bounds["min"] = flt.range_min
            if flt.range_max is not None:
                r_bounds["max"] = flt.range_max
            if r_bounds:
                flt_dict_item["range"] = r_bounds
        else:
            if flt.formula:
                flt_dict_item["formula"] = resolve_formula_references(flt.formula, raw_to_slug)
            if flt.behavior == "exclude":
                flt_dict_item["behavior"] = "exclude"
            if flt.values:
                flt_dict_item["values"] = list(flt.values)
        filters_out[flt_slug] = flt_dict_item
    return filters_out


def _emit_filters_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
    raw_to_slug: Dict[str, str],
) -> None:
    """Emit `filters` DSL block."""
    filters_out = _filters_to_dsl_dict(ir.filters, raw_to_slug)
    if filters_out:
        data["filters"] = filters_out


def _emit_hierarchies_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
    raw_to_slug: Dict[str, str],
) -> None:
    """Emit `hierarchies` DSL block."""
    hierarchies_out: Dict[str, Any] = {}
    for h in ir.hierarchies:
        h_name = h.name or "Hierarchy"
        h_slug = slugify(h_name)
        h_levels = []
        for lvl in h.levels:
            raw_f = lvl.strip("[]")
            h_levels.append(raw_to_slug.get(raw_f, slugify(raw_f)))
        hierarchies_out[h_slug] = {"label": h_name, "levels": h_levels}
    if hierarchies_out:
        data["hierarchies"] = hierarchies_out


def _emit_extract_dsl(
    ir: TableauDataSourceIR,
    data: Dict[str, Any],
    raw_to_slug: Dict[str, str],
) -> None:
    """Emit `extract` DSL block."""
    if not ir.extract:
        return
    ext_dict: Dict[str, Any] = {"enabled": ir.extract.enabled}
    if ir.extract.object_id:
        ext_dict["storage"] = "physical"
    if ir.extract.units:
        ext_dict["units"] = ir.extract.units
    if ir.extract.count and str(ir.extract.count) != "-1":
        try:
            ext_dict["count"] = int(ir.extract.count)
        except ValueError:
            pass
    if ir.extract.dbname:
        ext_dict["database"] = ir.extract.dbname
    if ir.extract.refresh:
        inc_key = (ir.extract.refresh.increment_key or "").strip("[]")
        if inc_key:
            ext_dict["refresh"] = {
                "type": "incremental",
                "increment_key": raw_to_slug.get(inc_key, slugify(inc_key)),
            }
        else:
            ext_dict["refresh"] = {"type": "full"}
    if ir.extract.filters:
        ext_filters = _filters_to_dsl_dict(ir.extract.filters, raw_to_slug)
        if ext_filters:
            ext_dict["filters"] = ext_filters
    data["extract"] = ext_dict
