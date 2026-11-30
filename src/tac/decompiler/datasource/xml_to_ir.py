"""Datasource XML to IR decompiler stage (Tableau `<datasource>` XML -> `DataSourceIR`).

Parses Tableau `<datasource>` XML elements into typed `DataSourceIR`
models (`xml_to_ir`) ready for conversion into human-authored YAML DSL
dictionaries via `ir_to_dsl`.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

from ...ir.schema import (
    DataSourceIR,
    TableauDataSourceIR,
    ConnectionIR,
    NamedConnectionIR,
    RelationIR,
    ColumnBindingIR,
    MetadataRecordIR,
    ExtractIR,
    ExtractRefreshIR,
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
)
from ...utils.naming import slugify

_USER_NS = "{http://www.tableausoftware.com/xml/user}"


def xml_to_ir(elem: ET.Element) -> TableauDataSourceIR:
    """Parse a Tableau `<datasource>` XML element into `TableauDataSourceIR`."""
    ds_name = slugify(elem.get("formatted-name") or elem.get("caption") or elem.get("name") or "datasource")
    ds_caption = elem.get("formatted-name") or elem.get("caption")
    xml_name = elem.get("name") or ""
    version = elem.get("version", "18.1")
    source_platform = elem.get("source-platform", "mac")

    folders, field_folder_map, date_options = _parse_folders_and_date_options_xml(elem)
    live_conn, named_connections, live_relation, cols_mapping = _parse_connection_xml(elem)
    object_graph = _parse_object_graph_xml(elem)
    fields = _parse_fields_xml(elem, field_folder_map)
    metadata_records = _parse_metadata_records_xml(elem)
    parameters = _parse_parameters_xml(elem)
    groups, sets = _parse_groups_and_sets_xml(elem)
    filters = _parse_filters_xml(elem)
    hierarchies = _parse_hierarchies_xml(elem)
    extract_ir = _parse_extract_xml(elem)

    return TableauDataSourceIR(
        name=ds_name,
        xml_name=xml_name,
        caption=ds_caption,
        version=version,
        source_platform=source_platform,
        live_connection=live_conn,
        named_connections=named_connections,
        live_relation=live_relation,
        extract=extract_ir,
        object_graph=object_graph,
        cols_mapping=cols_mapping,
        metadata_records=metadata_records,
        fields=fields,
        parameters=parameters,
        groups=groups,
        sets=sets,
        hierarchies=hierarchies,
        folders=folders,
        filters=filters,
        date_options=date_options,
    )


def _parse_folders_and_date_options_xml(
    elem: ET.Element,
) -> Tuple[List[FolderIR], Dict[str, str], Dict[str, str]]:
    """Parse `<folders-common>` and `<date-options>` elements."""
    folders: List[FolderIR] = []
    field_folder_map: Dict[str, str] = {}
    folder_nodes = elem.findall("folders-common/folder") or elem.findall("folder")
    for f_node in folder_nodes:
        f_name = f_node.get("name")
        if f_name:
            f_items = []
            for fi in f_node.findall("folder-item"):
                item_name = fi.get("name")
                if item_name:
                    f_items.append(item_name)
                    field_folder_map[item_name] = f_name
            folders.append(FolderIR(name=f_name, fields=f_items))

    date_opts_elem = elem.find("date-options")
    date_options = (
        dict(date_opts_elem.attrib)
        if date_opts_elem is not None and date_opts_elem.attrib
        else {}
    )
    return folders, field_folder_map, date_options


def _parse_relation_xml(rel_elem: ET.Element) -> RelationIR:
    """Parse an XML `<relation>` element into `RelationIR`."""
    rel_type = rel_elem.get("type", "table")
    if rel_type == "collection":
        children = [_parse_relation_xml(c) for c in rel_elem.findall("relation")]
        return RelationIR(
            type="collection",
            name=rel_elem.get("name", "collection"),
            children=children,
        )

    if rel_type == "join":
        join_type = rel_elem.get("join", "inner")
        clause = rel_elem.find("clause")
        operator = "="
        on_left = ""
        on_right = ""
        if clause is not None:
            expr = clause.find("expression")
            while expr is not None and expr.get("op", "").upper() in ("AND", "OR"):
                expr = expr.find("expression")
            if expr is not None:
                operator = expr.get("op", "=")
                sub_exprs = expr.findall("expression")
                if len(sub_exprs) >= 2:
                    on_left = sub_exprs[0].get("op", "")
                    on_right = sub_exprs[1].get("op", "")
        child_rels = [c for c in list(rel_elem) if c.tag == "relation"]
        left_ir = _parse_relation_xml(child_rels[0]) if len(child_rels) > 0 else None
        right_ir = _parse_relation_xml(child_rels[1]) if len(child_rels) > 1 else None
        return RelationIR(
            type="join",
            name=rel_elem.get("name", "join"),
            join_type=join_type,
            operator=operator,
            on_left=on_left,
            on_right=on_right,
            left=left_ir,
            right=right_ir,
        )

    if rel_type in ("text", "custom_sql"):
        return RelationIR(
            type="text",
            name=rel_elem.get("name", "Custom SQL Query"),
            connection=rel_elem.get("connection"),
            query=rel_elem.text.strip() if rel_elem.text else "",
        )

    tbl_raw = rel_elem.get("table", "")
    parts = [p.strip("[]") for p in tbl_raw.split(".") if p]
    tbl_name = parts[-1] if parts else rel_elem.get("name", "")
    schema_name = parts[-2] if len(parts) >= 2 else rel_elem.get("schema")
    return RelationIR(
        type="table",
        name=rel_elem.get("name", tbl_name or "main_table"),
        table=tbl_raw or None,
        connection=rel_elem.get("connection"),
        schema_name=schema_name,
        table_name=tbl_name,
    )


def _parse_connection_xml(
    elem: ET.Element,
) -> Tuple[Optional[ConnectionIR], List[NamedConnectionIR], Optional[RelationIR], List[ColumnBindingIR]]:
    """Parse `<connection>`, `<named-connections>`, `<cols>`, and `<relation>`."""
    live_conn: Optional[ConnectionIR] = None
    named_connections: List[NamedConnectionIR] = []
    live_relation: Optional[RelationIR] = None
    cols_mapping: List[ColumnBindingIR] = []

    conn_elem = elem.find("connection")
    if conn_elem is None:
        return None, named_connections, None, cols_mapping

    for nc in conn_elem.findall("named-connections/named-connection"):
        inner_c = nc.find("connection")
        if inner_c is None:
            continue
        named_connections.append(
            NamedConnectionIR(
                name=nc.get("name", ""),
                caption=nc.get("caption"),
                class_type=inner_c.get("class", "generic"),
                attributes=dict(inner_c.attrib),
            )
        )

    nc_elem = conn_elem.find("named-connections/named-connection")
    inner = nc_elem.find("connection") if nc_elem is not None else None
    if inner is not None:
        live_conn = ConnectionIR(
            class_type=inner.get("class", "generic"),
            connection_type=inner.get("connection-type"),
            has_named_connections=True,
            server=inner.get("server") or conn_elem.get("server"),
            database=inner.get("dbname") or conn_elem.get("dbname"),
            schema_name=inner.get("schema"),
            warehouse=inner.get("warehouse"),
            username=inner.get("username") or conn_elem.get("username"),
            initial_sql=inner.get("initial-sql") or conn_elem.get("initial-sql"),
            file_id=inner.get("cloudFileId") or inner.get("file-id") or inner.get("googleSheetId"),
            filename=inner.get("cloudFileName") or inner.get("filename"),
        )
    else:
        live_conn = ConnectionIR(
            class_type=conn_elem.get("class", "generic"),
            has_named_connections=False,
            server=conn_elem.get("server"),
            database=conn_elem.get("dbname"),
            username=conn_elem.get("username"),
            initial_sql=conn_elem.get("initial-sql"),
        )

    cols_map_elem = conn_elem.find("cols")
    if cols_map_elem is not None:
        for m in cols_map_elem.findall("map"):
            k = m.get("key")
            v = m.get("value")
            if k and v:
                parts = [p.strip("[]") for p in v.split(".")]
                if len(parts) >= 2:
                    cols_mapping.append(ColumnBindingIR(key=k, table_target=parts[0], remote_name=parts[1]))
                else:
                    cols_mapping.append(ColumnBindingIR(key=k, table_target="", remote_name=parts[0]))

    rel_elem = conn_elem.find("relation")
    if rel_elem is not None:
        live_relation = _parse_relation_xml(rel_elem)

    return live_conn, named_connections, live_relation, cols_mapping


def _parse_object_graph_xml(elem: ET.Element) -> Optional[ObjectGraphIR]:
    """Parse Tableau 2020.2+ `<object-graph>` logical tables and relationships."""
    og_elem = elem.find("object-graph")
    if og_elem is None:
        return None

    objects: List[LogicalObjectIR] = []
    objects_elem = og_elem.find("objects")
    if objects_elem is not None:
        for obj in objects_elem.findall("object"):
            obj_id = obj.get("id") or ""
            obj_caption = obj.get("caption") or ""
            props = obj.find("properties")
            rel = props.find("relation") if props is not None else None
            if rel is not None:
                rel_ir = _parse_relation_xml(rel)
            else:
                fallback_name = obj_caption or (slugify(obj_id) if obj_id else "table")
                rel_ir = RelationIR(type="table", name=fallback_name, table_name=fallback_name)
            objects.append(LogicalObjectIR(id=obj_id, caption=obj_caption, relation=rel_ir))

    relationships: List[RelationshipIR] = []
    rels_elem = og_elem.find("relationships")
    if rels_elem is not None:
        for r in rels_elem.findall("relationship"):
            first_ep = r.find("first-end-point")
            second_ep = r.find("second-end-point")
            left_obj = first_ep.get("object-id", "") if first_ep is not None else ""
            right_obj = second_ep.get("object-id", "") if second_ep is not None else ""
            expr = r.find(".//expression")
            operator = "="
            on_left = ""
            on_right = ""
            if expr is not None:
                operator = expr.get("op", "=")
                sub_exprs = expr.findall("expression")
                if len(sub_exprs) >= 2:
                    on_left = sub_exprs[0].get("op", "")
                    on_right = sub_exprs[1].get("op", "")
            card: Optional[str] = None
            if second_ep is not None and (
                second_ep.get("unique-key") == "true" or second_ep.get("is-db-set-unique-key") == "true"
            ):
                card = "many_to_one"
            ref_int: Optional[str] = None
            if (
                first_ep is not None
                and second_ep is not None
                and first_ep.get("guaranteed-value") == "true"
                and second_ep.get("guaranteed-value") == "true"
            ):
                ref_int = "all"
            relationships.append(
                RelationshipIR(
                    left_object_id=left_obj,
                    right_object_id=right_obj,
                    on_left=on_left,
                    on_right=on_right,
                    operator=operator,
                    cardinality=card,
                    referential_integrity=ref_int,
                )
            )
    return ObjectGraphIR(objects=objects, relationships=relationships)


def _parse_column_aliases_xml(col: ET.Element) -> Dict[str, str]:
    """Parse `<aliases><alias key=... value=.../></aliases>` from a `<column>` element."""
    aliases: Dict[str, str] = {}
    alias_parent = col.find("aliases")
    if alias_parent is not None:
        for a in alias_parent.findall("alias"):
            k = a.get("key", "").strip('"')
            if a.get("value") is not None:
                aliases[k] = str(a.get("value"))
    return aliases


def _parse_fields_xml(
    elem: ET.Element,
    field_folder_map: Dict[str, str],
) -> List[FieldIR]:
    """Parse `<column>` elements (both physical columns and calculations) into `FieldIR`."""
    fields: List[FieldIR] = []
    for col in elem.findall("column"):
        raw_name = col.get("name", "")
        datatype = col.get("datatype", "")
        if datatype == "table" or "__tableau_internal_object_id__" in raw_name:
            continue

        caption = col.get("caption")
        calc_elem = col.find("calculation")
        if calc_elem is not None:
            calc_cls = calc_elem.get("class", "tableau")
            bins_dict: Dict[str, List[str]] = {}
            if calc_cls != "tableau":
                for b in calc_elem.findall("bin"):
                    b_val = b.get("value", "").strip()
                    if b_val.startswith('"') and b_val.endswith('"') and len(b_val) >= 2:
                        b_val = b_val[1:-1]
                    b_val = b_val.replace(r'\"', '"')
                    members = []
                    for v in b.findall("value"):
                        if v.text:
                            m = v.text.strip()
                            if m.startswith('"') and m.endswith('"') and len(m) >= 2:
                                m = m[1:-1]
                            m = m.replace(r'\"', '"')
                            members.append(m)
                    bins_dict[b_val] = members

            aliases = _parse_column_aliases_xml(col)
            fields.append(
                FieldIR(
                    id=raw_name,
                    caption=caption,
                    datatype=datatype or "real",
                    role=col.get("role", "measure"),
                    type=col.get("type", "quantitative"),
                    is_calculation=True,
                    formula=calc_elem.get("formula", "").strip(),
                    calc_class=calc_cls,
                    aggregation=col.get("aggregation"),
                    default_format=col.get("default-format"),
                    semantic_role=col.get("semantic-role"),
                    hidden=col.get("hidden") == "true",
                    folder=field_folder_map.get(raw_name),
                    aliases=aliases,
                    bins=bins_dict,
                    column_ref=calc_elem.get("column"),
                    size_parameter=calc_elem.get("size-parameter"),
                    new_bin=calc_elem.get("new-bin") == "true",
                    decimals=calc_elem.get("decimals"),
                    peg=calc_elem.get("peg"),
                )
            )
        else:
            aliases = _parse_column_aliases_xml(col)

            fields.append(
                FieldIR(
                    id=raw_name,
                    caption=caption,
                    datatype=datatype or "string",
                    role=col.get("role", "dimension"),
                    type=col.get("type", "nominal"),
                    is_calculation=False,
                    aggregation=col.get("aggregation"),
                    default_format=col.get("default-format"),
                    semantic_role=col.get("semantic-role"),
                    hidden=col.get("hidden") == "true",
                    folder=field_folder_map.get(raw_name),
                    aliases=aliases,
                )
            )
    return fields


def _parse_metadata_records_xml(elem: ET.Element) -> List[MetadataRecordIR]:
    """Parse `<metadata-record class='column'>` elements into `MetadataRecordIR`."""
    metadata_records: List[MetadataRecordIR] = []
    for idx, mr in enumerate(elem.findall(".//metadata-record")):
        if mr.get("class") != "column":
            continue
        loc_elem = mr.find("local-name")
        if loc_elem is None or not loc_elem.text:
            continue
        rem_elem = mr.find("remote-name")
        parent_elem = mr.find("parent-name")
        type_elem = mr.find("local-type")
        rem_type_elem = mr.find("remote-type")
        agg_elem = mr.find("aggregation")
        metadata_records.append(
            MetadataRecordIR(
                local_name=loc_elem.text,
                remote_name=rem_elem.text if rem_elem is not None and rem_elem.text else loc_elem.text.strip("[]"),
                parent_name=parent_elem.text if parent_elem is not None and parent_elem.text else "",
                remote_type=rem_type_elem.text if rem_type_elem is not None and rem_type_elem.text else "129",
                local_type=type_elem.text if type_elem is not None and type_elem.text else "string",
                ordinal=idx,
                aggregation=agg_elem.text if agg_elem is not None else None,
            )
        )
    return metadata_records


def _parse_parameter_xml(col: ET.Element) -> ParameterIR:
    """Parse a parameter `<column>` element into `ParameterIR`."""
    raw_name = col.get("name", "")
    caption = col.get("caption") or ""
    datatype = col.get("datatype", "string")
    val: Any = col.get("value")
    if val and isinstance(val, str) and val.startswith('"') and val.endswith('"') and len(val) >= 2:
        val = val[1:-1]
    elif val:
        if datatype == "integer" and str(val).isdigit():
            val = int(val)
        elif datatype == "real":
            try:
                val = float(val)
            except ValueError:
                pass
        elif datatype == "boolean":
            val = str(val).lower() == "true"

    domain_type = col.get("param-domain-type")
    default_format = col.get("default-format")

    range_min: Any = None
    range_max: Any = None
    range_granularity: Any = None
    range_extra: Dict[str, Any] = {}
    range_elem = col.find("range")
    if range_elem is not None:
        for k, v in range_elem.attrib.items():
            attr = "granularity" if k == "step" else k
            parsed_v: Any = v
            if datatype == "integer":
                try:
                    parsed_v = int(v)
                except ValueError:
                    pass
            elif datatype == "real":
                try:
                    parsed_v = float(v)
                except ValueError:
                    pass
            if attr == "min":
                range_min = parsed_v
            elif attr == "max":
                range_max = parsed_v
            elif attr == "granularity":
                range_granularity = parsed_v
            else:
                range_extra[attr] = parsed_v

    allowable_values: Optional[List[Any]] = None
    members_elem = col.find("members")
    if members_elem is not None:
        members = []
        for m in members_elem.findall("member"):
            m_val = m.get("value")
            if m_val is not None:
                if m_val.startswith('"') and m_val.endswith('"') and len(m_val) >= 2:
                    m_val = m_val[1:-1]
                members.append(m_val)
        if members:
            allowable_values = members

    aliases: Dict[str, str] = {}
    alias_parent = col.find("aliases")
    if alias_parent is not None:
        for a in alias_parent.findall("alias"):
            k = a.get("key", "").strip('"')
            if a.get("value") is not None:
                aliases[k] = str(a.get("value"))

    formula: Optional[str] = None
    calc_elem = col.find("calculation")
    if calc_elem is not None:
        f = calc_elem.get("formula", "").strip()
        f_inner = f[1:-1] if (f.startswith('"') and f.endswith('"') and len(f) >= 2) else f
        if f_inner != str(val) and f != str(val):
            formula = f

    return ParameterIR(
        id=raw_name,
        caption=caption,
        datatype=datatype,
        role=col.get("role", "measure"),
        type=col.get("type", "nominal"),
        value=val,
        formula=formula,
        default_format=default_format,
        domain_type=domain_type,
        range_min=range_min,
        range_max=range_max,
        range_granularity=range_granularity,
        range_extra=range_extra,
        allowable_values=allowable_values,
        aliases=aliases,
    )


def _parse_parameters_xml(elem: ET.Element) -> List[ParameterIR]:
    """Parse `<datasource-dependencies datasource='Parameters'>` into `ParameterIR`."""
    parameters: List[ParameterIR] = []
    for dep in elem.findall("datasource-dependencies"):
        if dep.get("datasource") == "Parameters":
            for p_col in dep.findall("column"):
                parameters.append(_parse_parameter_xml(p_col))
    return parameters


def _parse_groups_and_sets_xml(elem: ET.Element) -> Tuple[List[GroupIR], List[SetIR]]:
    """Parse `<group>` elements into `GroupIR` and `SetIR`."""
    groups: List[GroupIR] = []
    sets: List[SetIR] = []
    for g in elem.findall("group"):
        g_id = g.get("name", "")
        g_caption = g.get("caption") or ""
        ui_builder = g.get(f"{_USER_NS}ui-builder") or g.get("user:ui-builder")
        if ui_builder == "filter-group":
            target_field = g.get("field", "")
            filter_expr: Optional[str] = None
            for gf in g.iter("groupfilter"):
                if gf.get("function") == "filter" and gf.get("expression"):
                    filter_expr = gf.get("expression")
                lvl = gf.get("level", "")
                if lvl and not target_field:
                    target_field = lvl
                if gf.get("function") == "empty-level" and gf.get("member") and not target_field:
                    target_field = gf.get("member", "")

            members_list: List[Any] = []
            if not filter_expr:
                members_list = [m.get("value") for m in g.findall("member") if m.get("value") is not None]
                if not members_list:
                    members_list = [
                        gf.get("member", "").strip('"')
                        for gf in g.iter("groupfilter")
                        if gf.get("function") == "member" and gf.get("member")
                    ]
            sets.append(
                SetIR(
                    id=g_id,
                    caption=g_caption,
                    field_id=target_field,
                    formula=filter_expr,
                    members=members_list,
                )
            )
        else:
            grp_items: Dict[str, List[Any]] = {}
            for gi in g.findall("group-item"):
                gi_name = gi.get("name", "")
                gi_members = [m.get("value") for m in gi.findall("member") if m.get("value") is not None]
                grp_items[gi_name] = gi_members
            if not grp_items:
                for gf in g.iter("groupfilter"):
                    if gf.get("function") == "member" and gf.get("member") is not None:
                        bucket = (
                            gf.get(f"{_USER_NS}ui-group-bucket")
                            or gf.get("user:ui-group-bucket")
                            or "Group"
                        )
                        m_val = gf.get("member", "").strip('"')
                        grp_items.setdefault(bucket, []).append(m_val)
            other_bucket = g.get(f"{_USER_NS}ui-other-bucket") or g.get("user:ui-other-bucket")
            target_field = g.get("field", "")
            if not target_field:
                for gf in g.iter("groupfilter"):
                    lvl = gf.get("level", "")
                    if lvl:
                        target_field = lvl
                        break
            groups.append(
                GroupIR(
                    id=g_id,
                    caption=g_caption,
                    field_id=target_field,
                    buckets=grp_items,
                    other_bucket=other_bucket,
                )
            )
    return groups, sets


def _parse_filters_xml(elem: ET.Element) -> List[FilterIR]:
    """Parse `<filter>` elements into `FilterIR`."""
    filters: List[FilterIR] = []
    for flt in elem.findall("filter"):
        col_target = flt.get("column", "")
        if not col_target.strip("[]"):
            continue
        min_elem = flt.find("min")
        max_elem = flt.find("max")
        if flt.get("class") == "quantitative" or min_elem is not None or max_elem is not None:
            r_min = min_elem.text.strip() if min_elem is not None and min_elem.text is not None else None
            r_max = max_elem.text.strip() if max_elem is not None and max_elem.text is not None else None
            filters.append(
                FilterIR(
                    field_id=col_target,
                    filter_class="quantitative",
                    range_min=r_min,
                    range_max=r_max,
                )
            )
        else:
            root_gf = flt.find("groupfilter")
            behavior = "include"
            if root_gf is not None and (
                root_gf.get("function") == "except"
                or root_gf.get(f"{_USER_NS}ui-enumeration") == "exclusive"
                or root_gf.get("user:ui-enumeration") == "exclusive"
            ):
                behavior = "exclude"
            gf_members = []
            for gf in flt.findall(".//groupfilter"):
                m = gf.get("member")
                if m is not None:
                    if m.startswith('"') and m.endswith('"') and len(m) >= 2:
                        m = m[1:-1]
                    gf_members.append(m)
            filters.append(
                FilterIR(
                    field_id=col_target,
                    filter_class="categorical",
                    formula=flt.get("formula"),
                    behavior=behavior,
                    values=gf_members if gf_members else None,
                )
            )
    return filters


def _parse_hierarchies_xml(elem: ET.Element) -> List[HierarchyIR]:
    """Parse `<drill-paths>` into `HierarchyIR`."""
    hierarchies: List[HierarchyIR] = []
    drill_paths = elem.find("drill-paths")
    if drill_paths is not None:
        for dp in drill_paths.findall("drill-path"):
            h_name = dp.get("name", "Hierarchy")
            h_levels = [f.text.strip() for f in dp.findall("field") if f.text and f.text.strip()]
            hierarchies.append(HierarchyIR(name=h_name, levels=h_levels))
    return hierarchies


def _parse_extract_xml(elem: ET.Element) -> Optional[ExtractIR]:
    """Parse `<extract>` into `ExtractIR`."""
    ext_elem = elem.find("extract")
    if ext_elem is None:
        return None
    conn_child = ext_elem.find("connection")
    dbname = conn_child.get("dbname", "") if conn_child is not None else ""
    ref_ir: Optional[ExtractRefreshIR] = None
    ref_child = ext_elem.find("refresh")
    if ref_child is not None:
        inc_key = ref_child.get("increment-key", "")
        ref_ir = ExtractRefreshIR(
            refresh_type="incremental" if inc_key.strip("[]") else "full",
            increment_key=inc_key or None,
        )
    return ExtractIR(
        enabled=ext_elem.get("enabled", "true").lower() in ("true", "yes", "1"),
        object_id=ext_elem.get("object-id", ""),
        dbname=dbname,
        units=ext_elem.get("units") or "",
        count=ext_elem.get("count") or "-1",
        refresh=ref_ir,
        filters=_parse_filters_xml(ext_elem),
    )
