"""Datasource IR to XML compiler stage (`DataSourceIR` -> `.tds` XML)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import List, Optional

from ...ir.schema import (
    DataSourceIR,
    TableauDataSourceIR,
    RelationIR,
    MetadataRecordIR,
    FieldIR,
    ParameterIR,
)


def emit_datasource_ir(
    ir: TableauDataSourceIR,
    ds_elem: Optional[ET.Element] = None,
    is_standalone: bool = True,
) -> ET.Element:
    """Serialize `TableauDataSourceIR` following the strict element sequence in Tableau XSD."""
    if ds_elem is None:
        ds_elem = ET.Element("datasource")
        ds_elem.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        ds_elem.set("version", ir.version or "18.1")
        ds_elem.set("name", ir.xml_name)

    # 0. Document Format Change Manifest
    if ir.change_manifest and (is_standalone or ir.explicit_change_manifest):
        man_elem = ET.SubElement(ds_elem, "document-format-change-manifest")
        for tag in ir.change_manifest:
            ET.SubElement(man_elem, tag)

    # 1. Connection & named-connections
    _emit_connection_ir(ir, ds_elem)

    # 2. Aliases
    if ir.aliases_enabled:
        aliases_elem = ET.SubElement(ds_elem, "aliases")
        aliases_elem.set("enabled", "yes")

    # 3. Columns & Calculations
    for f in ir.fields:
        _emit_field_ir(f, ds_elem)

    # 4. Groups & Sets
    _emit_groups_and_sets_ir(ir, ds_elem)

    # 5. Drill-paths / Hierarchies
    if ir.hierarchies:
        dp_parent = ET.SubElement(ds_elem, "drill-paths")
        for h in ir.hierarchies:
            dp = ET.SubElement(dp_parent, "drill-path")
            if h.name:
                dp.set("name", h.name)
            for lvl in h.levels:
                ET.SubElement(dp, "field").text = lvl

    # 6. Folders
    if ir.folders:
        fc_elem = ET.SubElement(ds_elem, "folders-common")
        for folder in ir.folders:
            f_elem = ET.SubElement(fc_elem, "folder")
            f_elem.set("name", folder.name)
            for member_id in folder.fields:
                fi = ET.SubElement(f_elem, "folder-item")
                fi.set("name", member_id)
                fi.set("type", "field")

    # 7. Extract
    _emit_extract_ir(ir, ds_elem)

    # 8. Layout
    has_folders = bool(ir.folders) or any(bool(f.folder) for f in ir.fields)
    if has_folders:
        l_elem = ET.SubElement(ds_elem, "layout")
        l_elem.set("dim-ordering", "alphabetic")
        l_elem.set("measure-ordering", "alphabetic")
        l_elem.set("show-structure", "false")

    # 9. Date options
    if ir.date_options:
        do_elem = ET.SubElement(ds_elem, "date-options")
        for k, v in ir.date_options.items():
            do_elem.set(k, v)

    # 10. Datasource dependencies (Parameters)
    if ir.parameters:
        dep_elem = ET.SubElement(ds_elem, "datasource-dependencies")
        dep_elem.set("datasource", "Parameters")
        for p in ir.parameters:
            _emit_parameter_ir(p, dep_elem)

    # 11. Filters
    _emit_filters_ir(ir, ds_elem)

    # 12. Object Graph (Logical Relations / Noodles)
    _emit_object_graph_ir(ir, ds_elem)

    return ds_elem


def _emit_connection_ir(ir: TableauDataSourceIR, ds_elem: ET.Element) -> None:
    conn = ir.live_connection
    if not conn:
        return

    conn_elem = ET.SubElement(ds_elem, "connection")
    conn_elem.set("class", "federated")

    if conn.class_type != "cloudfile:googledrive-excel-direct":
        if conn.server is not None:
            conn_elem.set("server", str(conn.server))
        if conn.database is not None:
            conn_elem.set("dbname", str(conn.database))
        if conn.authentication is not None:
            conn_elem.set("authentication", str(conn.authentication))

    if ir.named_connections:
        nc_parent = ET.SubElement(conn_elem, "named-connections")
        for nc in ir.named_connections:
            nc_elem = ET.SubElement(nc_parent, "named-connection")
            nc_elem.set("name", nc.name)
            nc_elem.set("caption", nc.caption)
            inner = ET.SubElement(nc_elem, "connection")
            inner.set("class", nc.class_type)
            for attr_k, attr_v in nc.attributes.items():
                inner.set(attr_k, attr_v)

    if ir.live_relation:
        _emit_relation_ir(ir.live_relation, conn_elem)

    if ir.cols_mapping:
        cols_elem = ET.SubElement(conn_elem, "cols")
        for cb in ir.cols_mapping:
            map_elem = ET.SubElement(cols_elem, "map")
            map_elem.set("key", cb.key)
            map_elem.set("value", cb.value)

    if ir.metadata_records:
        _emit_metadata_records_ir(ir.metadata_records, conn_elem)


def _emit_relation_ir(rel: RelationIR, parent: ET.Element) -> ET.Element:
    if rel.type == "union":
        union_elem = ET.SubElement(parent, "relation")
        union_elem.set("name", rel.name or "union")
        union_elem.set("type", "union")
        for child in rel.children:
            _emit_relation_ir(child, union_elem)
        return union_elem

    if rel.type == "collection":
        rel_elem = ET.SubElement(parent, "relation")
        rel_elem.set("name", rel.name or "collection")
        rel_elem.set("type", "collection")
        for child in rel.children:
            _emit_relation_ir(child, rel_elem)
        return rel_elem

    if rel.type == "join":
        join_elem = ET.SubElement(parent, "relation")
        join_elem.set("type", "join")
        join_elem.set("join", rel.join_type or "inner")
        clause = ET.SubElement(join_elem, "clause")
        clause.set("type", "join")
        expr = ET.SubElement(clause, "expression")
        expr.set("op", rel.operator or "=")
        if rel.on_left:
            ET.SubElement(expr, "expression").set("op", rel.on_left)
        if rel.on_right:
            ET.SubElement(expr, "expression").set("op", rel.on_right)
        if rel.left:
            _emit_relation_ir(rel.left, join_elem)
        if rel.right:
            _emit_relation_ir(rel.right, join_elem)
        return join_elem

    if rel.type == "text":
        rel_elem = ET.SubElement(parent, "relation")
        if rel.connection:
            rel_elem.set("connection", rel.connection)
        rel_elem.set("name", rel.name)
        rel_elem.set("type", "text")
        rel_elem.text = rel.query or ""
        return rel_elem

    rel_elem = ET.SubElement(parent, "relation")
    if rel.connection:
        rel_elem.set("connection", rel.connection)
    rel_elem.set("name", rel.name)
    rel_elem.set("type", "table")
    if rel.table:
        rel_elem.set("table", rel.table)
    return rel_elem


def _emit_metadata_records_ir(records: List[MetadataRecordIR], parent_conn: ET.Element) -> None:
    if not records:
        return
    mr_elem = ET.SubElement(parent_conn, "metadata-records")
    for mr in records:
        rec = ET.SubElement(mr_elem, "metadata-record")
        rec.set("class", "column")
        ET.SubElement(rec, "remote-name").text = mr.remote_name
        ET.SubElement(rec, "remote-type").text = mr.remote_type
        ET.SubElement(rec, "local-name").text = mr.local_name
        ET.SubElement(rec, "parent-name").text = mr.parent_name
        ET.SubElement(rec, "remote-alias").text = mr.remote_name
        ET.SubElement(rec, "ordinal").text = str(mr.ordinal)
        ET.SubElement(rec, "local-type").text = mr.local_type
        if mr.aggregation:
            ET.SubElement(rec, "aggregation").text = mr.aggregation
        ET.SubElement(rec, "contains-null").text = "true" if mr.contains_null else "false"
        if mr.object_id:
            ET.SubElement(rec, "object-id").text = mr.object_id


def _emit_field_ir(f: FieldIR, ds_elem: ET.Element) -> None:
    if f.datatype == "table" or "__tableau_internal_object_id__" in f.id:
        return

    col_elem = ET.SubElement(ds_elem, "column")
    col_elem.set("datatype", f.datatype)
    col_elem.set("name", f.id)
    col_elem.set("role", f.role)
    col_elem.set("type", f.type)

    if f.caption:
        col_elem.set("caption", f.caption)

    if f.hidden:
        col_elem.set("hidden", "true")
    if f.aggregation:
        col_elem.set("aggregation", f.aggregation)
    if f.datatype_customized:
        col_elem.set("datatype-customized", "true")
    if f.default_format is not None:
        col_elem.set("default-format", f.default_format)
    if f.semantic_role is not None:
        col_elem.set("semantic-role", f.semantic_role)

    if f.is_calculation:
        calc_tag = ET.SubElement(col_elem, "calculation")
        calc_tag.set("class", f.calc_class or "tableau")
        if f.formula:
            calc_tag.set("formula", f.formula)
        if f.column_ref:
            calc_tag.set("column", f.column_ref)
        if f.new_bin:
            calc_tag.set("new-bin", "true")
        if f.decimals is not None:
            calc_tag.set("decimals", f.decimals)
        if f.peg is not None:
            calc_tag.set("peg", f.peg)
        if f.size_parameter:
            calc_tag.set("size-parameter", f.size_parameter)
        if f.bins:
            for b_name, b_members in f.bins.items():
                b_elem = ET.SubElement(calc_tag, "bin")
                b_elem.set("default-name", "false")
                val_str = f'"{b_name}"' if not (str(b_name).startswith('"') and str(b_name).endswith('"')) else str(b_name)
                b_elem.set("value", val_str)
                for m in b_members:
                    v_elem = ET.SubElement(b_elem, "value")
                    m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                    v_elem.text = m_str

    if f.aliases:
        aliases_elem = ET.SubElement(col_elem, "aliases")
        for k, v in sorted(f.aliases.items()):
            a_elem = ET.SubElement(aliases_elem, "alias")
            k_str = f'"{k}"' if not (str(k).startswith('"') and str(k).endswith('"')) else str(k)
            a_elem.set("key", k_str)
            a_elem.set("value", str(v))


def _emit_groups_and_sets_ir(ir: TableauDataSourceIR, ds_elem: ET.Element) -> None:
    for g in ir.groups:
        g_elem = ET.SubElement(ds_elem, "group")
        g_elem.set("caption", g.caption)
        g_elem.set("name", g.id)
        if g.other_bucket:
            g_elem.set("user:ui-other-bucket", g.other_bucket)
        union_gf = ET.SubElement(g_elem, "groupfilter")
        union_gf.set("function", "union")
        for grp_label, members in g.buckets.items():
            for m in members:
                m_gf = ET.SubElement(union_gf, "groupfilter")
                m_gf.set("function", "member")
                if g.field_id:
                    m_gf.set("level", g.field_id)
                m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                m_gf.set("member", m_str)
                m_gf.set("user:ui-group-bucket", str(grp_label))

    for s in ir.sets:
        s_elem = ET.SubElement(ds_elem, "group")
        s_elem.set("name", s.id)
        if s.caption:
            s_elem.set("caption", s.caption)
        s_elem.set("user:ui-builder", "filter-group")

        if s.formula:
            flt_gf = ET.SubElement(s_elem, "groupfilter")
            flt_gf.set("expression", s.formula)
            flt_gf.set("function", "filter")
            flt_gf.set("user:ui-filter-by-field", "true")
            flt_gf.set("user:ui-marker", "filter-by")
            lvl_gf = ET.SubElement(flt_gf, "groupfilter")
            lvl_gf.set("function", "level-members")
            if s.field_id:
                lvl_gf.set("level", s.field_id)
            lvl_gf.set("user:ui-enumeration", "all")
            lvl_gf.set("user:ui-marker", "enumerate")
        elif not s.members:
            gf = ET.SubElement(s_elem, "groupfilter")
            gf.set("function", "empty-level")
            if s.field_id:
                gf.set("member", s.field_id)
        else:
            union_gf = ET.SubElement(s_elem, "groupfilter")
            union_gf.set("function", "union")
            union_gf.set("user:ui-domain", "database")
            union_gf.set("user:ui-enumeration", "inclusive")
            union_gf.set("user:ui-marker", "enumerate")
            for m in s.members:
                m_gf = ET.SubElement(union_gf, "groupfilter")
                m_gf.set("function", "member")
                if s.field_id:
                    m_gf.set("level", s.field_id)
                m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                m_gf.set("member", m_str)


def _emit_extract_ir(ir: TableauDataSourceIR, ds_elem: ET.Element) -> None:
    ext = ir.extract
    if not ext:
        return

    ext_elem = ET.SubElement(ds_elem, "extract")
    ext_elem.set("enabled", "true" if ext.enabled else "false")
    ext_elem.set("units", ext.units or "records")
    ext_elem.set("count", str(ext.count or "-1"))
    ext_elem.set("object-id", ext.object_id)

    if ext.dbname:
        c_elem = ET.SubElement(ext_elem, "connection")
        c_elem.set("access_mode", "readonly")
        c_elem.set("authentication", "auth-none")
        c_elem.set("author-locale", "en_US")
        c_elem.set("class", "hyper")
        c_elem.set("dbname", ext.dbname)
        c_elem.set("default-settings", "yes")
        c_elem.set("schema", "Extract")
        c_elem.set("sslmode", "")
        c_elem.set("tablename", "Extract")
        c_elem.set("username", "")

        if ext.relation:
            _emit_relation_ir(ext.relation, c_elem)

        if ext.cols:
            cols_elem = ET.SubElement(c_elem, "cols")
            for cb in ext.cols:
                m_el = ET.SubElement(cols_elem, "map")
                m_el.set("key", cb.key)
                m_el.set("value", cb.value)

        if ext.metadata_records:
            _emit_metadata_records_ir(ext.metadata_records, c_elem)

    if ext.refresh:
        ref_elem = ET.SubElement(ext_elem, "refresh")
        if ext.refresh.refresh_type == "incremental" and ext.refresh.increment_key:
            ref_elem.set("increment-key", ext.refresh.increment_key)
        else:
            ref_elem.set("increment-key", "")

    if ext.filters:
        _emit_filter_list_ir(ext.filters, ext_elem)


def _emit_parameter_ir(p: ParameterIR, parent: ET.Element) -> ET.Element:
    col = ET.SubElement(parent, "column")
    col.set("caption", p.caption)
    col.set("datatype", p.datatype)
    col.set("name", p.id)
    col.set("role", p.role)
    col.set("type", p.type)
    if p.default_format is not None:
        col.set("default-format", p.default_format)
    if p.domain_type:
        col.set("param-domain-type", p.domain_type)

    if p.value is not None:
        val_str = str(p.value)
        if p.datatype == "string" and not (val_str.startswith('"') and val_str.endswith('"')):
            val_str = f'"{val_str}"'
        col.set("value", val_str)

    f_val = p.formula
    if not f_val and p.value is not None:
        f_val = f'"{p.value}"' if p.datatype == "string" else str(p.value)
    if f_val:
        c_elem = ET.SubElement(col, "calculation")
        c_elem.set("class", "tableau")
        c_elem.set("formula", str(f_val))

    if p.aliases:
        a_parent = ET.SubElement(col, "aliases")
        for k, v in p.aliases.items():
            a_elem = ET.SubElement(a_parent, "alias")
            k_str = str(k)
            if p.datatype == "string" and not (k_str.startswith('"') and k_str.endswith('"')):
                k_str = f'"{k_str}"'
            a_elem.set("key", k_str)
            a_elem.set("value", str(v))

    if p.allowable_values is not None:
        m_elem = ET.SubElement(col, "members")
        for val_item in p.allowable_values:
            mem = ET.SubElement(m_elem, "member")
            val_str = str(val_item)
            if p.datatype == "string" and not (val_str.startswith('"') and val_str.endswith('"')):
                val_str = f'"{val_str}"'
            mem.set("value", val_str)
    elif p.range_min is not None or p.range_max is not None or p.range_granularity is not None or p.range_extra:
        r_elem = ET.SubElement(col, "range")
        if p.range_granularity is not None:
            r_elem.set("granularity", str(p.range_granularity))
        if p.range_max is not None:
            r_elem.set("max", str(p.range_max))
        if p.range_min is not None:
            r_elem.set("min", str(p.range_min))
        for rk, rv in p.range_extra.items():
            r_elem.set(str(rk), str(rv))
    return col


def _emit_filters_ir(ir: TableauDataSourceIR, ds_elem: ET.Element) -> None:
    _emit_filter_list_ir(ir.filters, ds_elem)


def _emit_filter_list_ir(filters: List[Any], parent_elem: ET.Element) -> None:
    for flt in filters:
        flt_elem = ET.SubElement(parent_elem, "filter")
        if flt.filter_class == "quantitative":
            flt_elem.set("class", "quantitative")
            if flt.field_id:
                flt_elem.set("column", flt.field_id)
            flt_elem.set("included-values", "in-range")
            if flt.range_min is not None:
                ET.SubElement(flt_elem, "min").text = str(flt.range_min)
            if flt.range_max is not None:
                ET.SubElement(flt_elem, "max").text = str(flt.range_max)
        else:
            flt_elem.set("class", "categorical")
            if flt.field_id:
                flt_elem.set("column", flt.field_id)
            if flt.formula:
                flt_elem.set("formula", flt.formula)
            if flt.values is not None:
                if flt.behavior == "exclude":
                    root_gf = ET.SubElement(flt_elem, "groupfilter")
                    root_gf.set("function", "except")
                    root_gf.set("user:ui-domain", "relevant")
                    root_gf.set("user:ui-enumeration", "exclusive")
                    root_gf.set("user:ui-marker", "enumerate")
                    lvl_gf = ET.SubElement(root_gf, "groupfilter")
                    lvl_gf.set("function", "level-members")
                    lvl_gf.set("level", flt.field_id)
                    union_gf = ET.SubElement(root_gf, "groupfilter")
                    union_gf.set("function", "union")
                    for v in flt.values:
                        v_elem = ET.SubElement(union_gf, "groupfilter")
                        v_elem.set("function", "member")
                        v_elem.set("level", flt.field_id)
                        v_str = f'"{v}"' if not (isinstance(v, str) and v.startswith('"')) else str(v)
                        v_elem.set("member", v_str)
                else:
                    root_gf = ET.SubElement(flt_elem, "groupfilter")
                    root_gf.set("function", "union")
                    root_gf.set("user:ui-domain", "database")
                    root_gf.set("user:ui-enumeration", "inclusive")
                    root_gf.set("user:ui-marker", "enumerate")
                    for v in flt.values:
                        v_elem = ET.SubElement(root_gf, "groupfilter")
                        v_elem.set("function", "member")
                        v_elem.set("level", flt.field_id)
                        v_str = f'"{v}"' if not (isinstance(v, str) and v.startswith('"')) else str(v)
                        v_elem.set("member", v_str)


def _emit_object_graph_ir(ir: TableauDataSourceIR, ds_elem: ET.Element) -> None:
    if not ir.object_graph or not ir.object_graph.objects:
        return

    og_elem = ET.SubElement(ds_elem, "object-graph")
    objects_elem = ET.SubElement(og_elem, "objects")

    for obj in ir.object_graph.objects:
        obj_elem = ET.SubElement(objects_elem, "object")
        obj_elem.set("id", obj.id)
        obj_elem.set("caption", obj.caption)

        props_elem = ET.SubElement(obj_elem, "properties")
        props_elem.set("context", "")
        _emit_relation_ir(obj.relation, props_elem)

        if obj.extract_relation:
            ext_props = ET.SubElement(obj_elem, "properties")
            ext_props.set("context", "extract")
            _emit_relation_ir(obj.extract_relation, ext_props)

    if ir.object_graph.relationships:
        rels_elem = ET.SubElement(og_elem, "relationships")
        for r in ir.object_graph.relationships:
            rel_item = ET.SubElement(rels_elem, "relationship")
            expr_elem = ET.SubElement(rel_item, "expression")
            expr_elem.set("op", r.operator or "=")
            ET.SubElement(expr_elem, "expression").set("op", r.on_left)
            ET.SubElement(expr_elem, "expression").set("op", r.on_right)

            first_ep = ET.SubElement(rel_item, "first-end-point")
            first_ep.set("object-id", r.left_object_id)

            second_ep = ET.SubElement(rel_item, "second-end-point")
            second_ep.set("object-id", r.right_object_id)

            card = (r.cardinality or "many_to_one").lower().replace("-", "_")
            if card in ("one_to_many", "one_to_one"):
                first_ep.set("unique-key", "true")
            if card in ("many_to_one", "one_to_one"):
                second_ep.set("unique-key", "true")

            ref_int = (r.referential_integrity or "some").lower()
            if ref_int == "all":
                first_ep.set("guaranteed-value", "true")
                second_ep.set("guaranteed-value", "true")


__all__ = ["emit_datasource_ir"]
