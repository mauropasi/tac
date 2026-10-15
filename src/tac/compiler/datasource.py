"""Datasource compiler implementation.

Handles connections, relations, object graphs, physical joins, metadata-records,
and column/filter/layout synthesis for Tableau data sources (.tds / .tdsx).
"""

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple
from ..yaml_codec import load_yaml
from ..xml_normalizer import to_canonical_xml_string
from ..validator import validate_datasource
from ..logger import get_logger
from ..naming import (
    TABLEAU_TYPE_MAP,
    slugify,
    resolve_formula_references,
    normalize_slug_to_geographic_role,
    normalize_slug_to_aggregation,
)

logger = get_logger()


class DatasourceCompilerMixin:
    """Mixin providing datasource compilation capabilities."""

    def _pack_standalone_datasource(self, ds_path: str) -> str:
        with open(ds_path, "r", encoding="utf-8") as f:
            ds_data = load_yaml(f.read())
        return self.pack_datasource_data(ds_data)

    def pack_datasource_data(self, ds_data: Dict[str, Any]) -> str:
        root = ET.Element("datasource")
        root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        # Modern Tableau TDS XML standard engine version
        root.set("version", "18.1")
        clean_name = ds_data.get("id") or ds_data.get("name") or slugify(ds_data.get("caption") or ds_data.get("formatted_name") or ds_data.get("label") or "datasource")
        root.set("name", clean_name)
        if "caption" in ds_data:
            root.set("caption", str(ds_data["caption"]))
            root.set("formatted-name", str(ds_data["caption"]))
        elif "formatted_name" in ds_data:
            root.set("caption", str(ds_data["formatted_name"]))
            root.set("formatted-name", str(ds_data["formatted_name"]))
        elif "label" in ds_data:
            root.set("caption", str(ds_data["label"]))
            root.set("formatted-name", str(ds_data["label"]))
        elif "name" in ds_data:
            root.set("caption", str(ds_data["name"]))
            root.set("formatted-name", str(ds_data["name"]))
        root.set("inline", "true")
        root.set("source-platform", str(ds_data.get("source_platform", "mac")))

        self._populate_datasource(ds_data, root, is_standalone=True)
        return to_canonical_xml_string(root)

    def _build_datasource_elem(self, ds_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        ds_elem = ET.SubElement(parent, "datasource")
        ds_name = ds_data.get("id") or ds_data.get("name")
        if ds_name:
            ds_elem.set("name", ds_name)
        if "caption" in ds_data:
            ds_elem.set("caption", ds_data["caption"])
        if ds_data.get("inline", True):
            ds_elem.set("inline", "true")
        if "version" in ds_data:
            ds_elem.set("version", str(ds_data["version"]))

        self._populate_datasource(ds_data, ds_elem, is_standalone=False)
        return ds_elem

    def _populate_datasource(self, ds_data: Dict[str, Any], ds_elem: ET.Element, is_standalone: bool = False) -> None:
        """Populate datasource XML following the strict sequence defined in Tableau XSD."""
        val_errors = validate_datasource(ds_data)
        if val_errors:
            raise ValueError(f"Datasource '{ds_data.get('name', 'unnamed')}' validation error: {'; '.join(val_errors)}")

        # 0. Document Format Change Manifest
        self._build_manifest_elem(ds_data, ds_elem, is_standalone)

        # 1. Connection & named-connections
        conn_elem = self._build_connection_elem(ds_data, ds_elem)

        # 2. Aliases
        if ds_data.get("aliases"):
            aliases_elem = ET.SubElement(ds_elem, "aliases")
            aliases_elem.set("enabled", "yes")

        # 3. Columns, Calculations, and Column-Instances
        col_items, calc_items, slug_to_id = self._build_columns_and_calcs_elem(ds_data, ds_elem)

        # 4. Groups and Sets
        self._build_groups_and_sets_elem(ds_data, ds_elem, slug_to_id)

        # 5. Drill-paths / Hierarchies
        self._build_hierarchies_elem(ds_data, ds_elem, slug_to_id)

        # 6. Folders
        has_field_folders = self._build_folders_elem(ds_data, ds_elem, col_items, calc_items)

        # 7. Extract
        self._build_extract_elem(ds_data, ds_elem)

        # 8. Layout
        self._build_layout_elem(ds_data, ds_elem, has_field_folders)

        # 9. Style
        if "style" in ds_data:
            s_elem = ET.SubElement(ds_elem, "style")
            self._dict_to_elem(ds_data["style"], s_elem)

        # 10. Semantic values
        if "semantic_values" in ds_data:
            sem_elem = ET.SubElement(ds_elem, "semantic-values")
            self._dict_to_elem(ds_data["semantic_values"], sem_elem)

        # 11. Date options
        self._build_date_options_elem(ds_data, ds_elem)

        # 12. Datasource dependencies (Parameters)
        self._build_datasource_dependencies_elem(ds_data, ds_elem)

        # 13. Filters
        self._build_filters_elem(ds_data, ds_elem)

        # 14. Object Graph (Logical Relations / Noodles)
        self._build_object_graph_elem(ds_data, ds_elem)

        # 15. Data Source Tree
        if "data_source_tree" in ds_data:
            dst_elem = ET.SubElement(ds_elem, "data-source-tree")
            self._dict_to_elem(ds_data["data_source_tree"], dst_elem)

    def _build_manifest_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element, is_standalone: bool) -> None:
        has_object_graph = "object_graph" in ds_data or (
            "model" in ds_data
            and "tables" in ds_data.get("model", {})
            and len(ds_data["model"]["tables"]) > 1
        )
        manifest_tags = ds_data.get("change_manifest") or []
        if (is_standalone or has_object_graph) and not manifest_tags:
            manifest_tags = [
                "ObjectModelEncapsulateLegacy",
                "ObjectModelExtractV2",
                "ObjectModelRelationshipPerfOptions",
                "ObjectModelTableType",
                "SchemaViewerObjectModel",
            ]
        if manifest_tags and (is_standalone or "change_manifest" in ds_data):
            man_elem = ET.SubElement(ds_elem, "document-format-change-manifest")
            for tag in manifest_tags:
                ET.SubElement(man_elem, tag)

    def _build_connection_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> Optional[ET.Element]:
        if "connection" not in ds_data:
            return None

        conn_data = ds_data["connection"]
        conn_elem = ET.SubElement(ds_elem, "connection")

        if "class" not in conn_data and "type" in conn_data:
            conn_type = conn_data["type"]
            if conn_type == "excel":
                conn_type = "excel-direct"
            elif conn_type in ("text", "csv", "flatfile"):
                conn_type = "textscan"

            conn_elem.set("class", "federated")
            if "server" in conn_data:
                conn_elem.set("server", str(conn_data["server"]))
            if "database" in conn_data:
                conn_elem.set("dbname", str(conn_data["database"]))
            if "username" in conn_data:
                conn_elem.set("username", str(conn_data["username"]))
            conn_elem.set("authentication", conn_data.get("authentication", "oauth"))

            nc_parent = ET.SubElement(conn_elem, "named-connections")
            nc_elem = ET.SubElement(nc_parent, "named-connection")
            nc_name = f"{conn_type}.main"
            self._current_nc_name = nc_name
            nc_elem.set("name", nc_name)
            nc_elem.set("caption", f"{conn_type.title()} Connection")
            inner = ET.SubElement(nc_elem, "connection")
            inner.set("class", conn_type)
            if conn_type == "excel-direct":
                inner.set("cleaning", "no")
                inner.set("compat", "no")
                inner.set("dataRefreshTime", "")
                inner.set("interpretationMode", "0")
                inner.set("validate", "no")
                inner.set("workgroup-auth-mode", "as-is")
            for attr, field in [("server", "server"), ("dbname", "database"), ("schema", "schema"), ("warehouse", "warehouse")]:
                if field in conn_data:
                    inner.set(attr, str(conn_data[field]))

            if "model" in ds_data and "tables" in ds_data["model"]:
                tables_map = ds_data["model"]["tables"]
                first_tbl_slug = list(tables_map.keys())[0] if tables_map else "relation_1"
                default_schema = conn_data.get("schema")

                active_nc_name = nc_name
                first_tbl_info = tables_map.get(first_tbl_slug, {})
                ps = first_tbl_info.get("physical_structure", {})
                if "extract" in ds_data and (first_tbl_slug.lower() == "extract" or ps.get("table_name", "").lower() == "extract"):
                    ext_data = ds_data["extract"]
                    ext_dbname = None
                    if isinstance(ext_data, dict):
                        if "database" in ext_data:
                            ext_dbname = ext_data["database"]
                        elif "dbname" in ext_data:
                            ext_dbname = ext_data["dbname"]
                        else:
                            for c in ext_data.get("children", []):
                                if c.get("tag") == "connection":
                                    ext_dbname = c.get("attrib", {}).get("dbname")
                                    break
                    if ext_dbname:
                        hyper_nc = ET.SubElement(nc_parent, "named-connection")
                        hyper_nc_name = "hyper.extract"
                        hyper_nc.set("name", hyper_nc_name)
                        hyper_nc.set("caption", "Extract")
                        hyper_inner = ET.SubElement(hyper_nc, "connection")
                        hyper_inner.set("authentication", "auth-none")
                        hyper_inner.set("author-locale", "en_US")
                        hyper_inner.set("class", "hyper")
                        hyper_inner.set("dbname", ext_dbname)
                        hyper_inner.set("default-settings", "yes")
                        active_nc_name = hyper_nc_name

                if len(tables_map) <= 1:
                    self._build_physical_relation(ps, first_tbl_slug, active_nc_name, conn_elem, default_schema)
                else:
                    logger.debug("Synthesizing multi-table relation collection for %d tables", len(tables_map))
                    rel_elem = ET.SubElement(conn_elem, "relation")
                    rel_elem.set("name", "collection")
                    rel_elem.set("type", "collection")
                    for t_slug, t_info in tables_map.items():
                        ps = t_info.get("physical_structure", {})
                        self._build_physical_relation(ps, t_slug, nc_name, rel_elem, default_schema)

                cols_elem = ET.SubElement(conn_elem, "cols")
                raw_cols = ds_data.get("columns", {})
                col_keys = list(raw_cols.keys()) if isinstance(raw_cols, dict) else [c.get("name", "").strip("[]") for c in raw_cols]
                for k in sorted(col_keys):
                    c_spec = raw_cols.get(k, {}) if isinstance(raw_cols, dict) else {}
                    tbl_target = c_spec.get("table") or first_tbl_slug
                    rem = c_spec.get("remote_name") or k
                    map_elem = ET.SubElement(cols_elem, "map")
                    map_elem.set("key", f"[{k}]")
                    map_elem.set("value", f"[{tbl_target}].[{rem}]")

                if "metadata_records" not in conn_data and raw_cols:
                    self._synthesize_metadata_records(raw_cols, conn_elem, first_tbl_slug)
        else:
            for attr in ["class", "dbname", "server", "username", "authentication"]:
                if attr in conn_data:
                    conn_elem.set(attr, str(conn_data[attr]))

            if "named_connections" in conn_data:
                nc_parent = ET.SubElement(conn_elem, "named-connections")
                for nc in conn_data["named_connections"]:
                    nc_elem = ET.SubElement(nc_parent, "named-connection")
                    if nc.get("caption") is not None:
                        nc_elem.set("caption", str(nc["caption"]))
                    if nc.get("name") is not None:
                        nc_elem.set("name", str(nc["name"]))
                    if "connection" in nc:
                        inner = ET.SubElement(nc_elem, "connection")
                        for k, v in nc["connection"].items():
                            inner.set(k, str(v))

            if "relation" in conn_data:
                rel = conn_data["relation"]
                if isinstance(rel, dict) and "tag" in rel:
                    rel_elem = ET.SubElement(conn_elem, rel.get("tag", "relation"))
                    self._dict_to_elem(rel, rel_elem)
                elif isinstance(rel, dict):
                    rel_elem = ET.SubElement(conn_elem, "relation")
                    for k, v in rel.items():
                        if k != "query":
                            rel_elem.set(k, str(v))
                    if "query" in rel:
                        rel_elem.text = rel["query"]

            if "cols_map" in conn_data:
                cols_elem = ET.SubElement(conn_elem, "cols")
                for k, v in sorted(conn_data["cols_map"].items()):
                    map_elem = ET.SubElement(cols_elem, "map")
                    map_elem.set("key", k)
                    map_elem.set("value", v)

            if "metadata_records" in conn_data:
                mr_elem = ET.SubElement(conn_elem, "metadata-records")
                self._dict_to_elem(conn_data["metadata_records"], mr_elem)

        return conn_elem

    def _build_columns_and_calcs_elem(
        self,
        ds_data: Dict[str, Any],
        ds_elem: ET.Element,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        # Standard Columns
        cols_input = ds_data.get("columns", [])
        col_items = []
        if isinstance(cols_input, dict):
            for slug, col in cols_input.items():
                item = dict(col)
                item["slug"] = slug
                if "name" not in item:
                    if "id" in item:
                        item["name"] = str(item["id"])
                    elif "remote_name" in item:
                        rem = str(item["remote_name"])
                        item["name"] = rem if rem.startswith("[") else f"[{rem}]"
                    else:
                        item["name"] = f"[{slug}]"
                if "caption" not in item and "label" in item:
                    item["caption"] = item["label"]
                if "datatype" not in item and "data_type" in item:
                    item["datatype"] = item["data_type"]
                if "default_format" not in item and "format" in item:
                    item["default_format"] = item["format"]
                col_items.append(item)
        elif isinstance(cols_input, list):
            col_items = cols_input

        for col in col_items:
            col_name = str(col.get("name", ""))
            col_dt = str(col.get("datatype", col.get("data_type", ""))).lower()
            if col_dt == "table" or "__tableau_internal_object_id__" in col_name:
                continue

            col_elem = ET.SubElement(ds_elem, "column")
            for attr in ["datatype", "name", "role", "type"]:
                if attr in col:
                    col_elem.set(attr, str(col[attr]))
            if col.get("caption") and col.get("caption") != col_name.strip("[]"):
                col_elem.set("caption", str(col["caption"]))
            if "type" not in col_elem.attrib:
                col_elem.set("type", "quantitative" if col_elem.get("role") == "measure" else "nominal")
            if col.get("hidden") is True or col.get("hidden") == "true":
                col_elem.set("hidden", "true")
            if "aggregation" in col:
                col_elem.set("aggregation", normalize_slug_to_aggregation(str(col["aggregation"])))
            if col.get("datatype_customized") is True:
                col_elem.set("datatype-customized", "true")
            if "default_format" in col:
                col_elem.set("default-format", str(col["default_format"]))
            if "geographic_role" in col:
                val = normalize_slug_to_geographic_role(str(col["geographic_role"]))
                col_elem.set("semantic-role", val)
            if "aliases" in col:
                aliases_elem = ET.SubElement(col_elem, "aliases")
                for k, v in sorted(col["aliases"].items()):
                    a_elem = ET.SubElement(aliases_elem, "alias")
                    k_str = f'"{k}"' if not (str(k).startswith('"') and str(k).endswith('"')) else str(k)
                    a_elem.set("key", k_str)
                    a_elem.set("value", str(v))

        # Build slug_to_id mapping for calculation formulas
        calcs_input = ds_data.get("calculations")
        calc_items = []
        slug_to_id: Dict[str, str] = {}
        if isinstance(calcs_input, dict):
            for slug, c_data in calcs_input.items():
                item = dict(c_data)
                if "id" in item:
                    item["name"] = item["id"]
                    if "label" in c_data:
                        item["caption"] = c_data["label"]
                    elif "name" in c_data:
                        item["caption"] = c_data["name"]
                    slug_to_id[slug] = str(item["id"])
                elif "name" in item and not str(item["name"]).startswith("["):
                    item["caption"] = item["name"]
                    target_name = f"[Calculation_{slug}]"
                    item["name"] = target_name
                    slug_to_id[slug] = target_name
                elif "label" in item:
                    item["caption"] = item["label"]
                    target_name = f"[Calculation_{slug}]"
                    item["name"] = target_name
                    slug_to_id[slug] = target_name
                else:
                    target_name = item.get("name") or f"[Calculation_{slug}]"
                    item["name"] = target_name
                    slug_to_id[slug] = str(target_name)
                if "datatype" not in item and "data_type" in item:
                    item["datatype"] = item["data_type"]
                if "default_format" not in item and "format" in item:
                    item["default_format"] = item["format"]
                calc_items.append(item)
        elif isinstance(calcs_input, list):
            calc_items = calcs_input
            for c in calc_items:
                if "name" in c:
                    slug_to_id[c["name"].strip("[]")] = c["name"]

        for c in col_items:
            slug = c.get("slug")
            c_name = c.get("name")
            if slug and c_name:
                slug_to_id[slug] = c_name
                slug_to_id[f"[{slug}]"] = c_name
            if c.get("remote_name") and c_name:
                rem = str(c["remote_name"])
                slug_to_id[slugify(rem)] = c_name
                slug_to_id[rem] = c_name
                slug_to_id[f"[{rem}]"] = c_name

        params_input = ds_data.get("parameters")
        if isinstance(params_input, dict):
            for p_slug, p_spec in params_input.items():
                p_id = p_spec.get("id") or p_spec.get("name") or f"[{p_slug}]" if isinstance(p_spec, dict) else f"[{p_slug}]"
                if not p_id.startswith("["):
                    p_id = f"[{p_id}]"
                target_ref = f"[Parameters].{p_id}"
                slug_to_id[p_slug] = target_ref
                slug_to_id[f"[{p_slug}]"] = target_ref

        # Render Calculations
        for calc in calc_items:
            calc_col = ET.SubElement(ds_elem, "column")
            if "name" in calc:
                calc_col.set("name", str(calc["name"]))
            if "caption" in calc:
                calc_col.set("caption", str(calc["caption"]))

            datatype = calc.get("datatype", "real")
            calc_col.set("datatype", str(datatype))

            role = calc.get("role") or ("measure" if datatype in ("real", "integer", "boolean") else "dimension")
            calc_col.set("role", str(role))

            col_type = calc.get("type") or ("quantitative" if role == "measure" else "nominal")
            calc_col.set("type", str(col_type))

            if calc.get("hidden") is True or calc.get("hidden") == "true":
                calc_col.set("hidden", "true")
            if "aggregation" in calc:
                calc_col.set("aggregation", normalize_slug_to_aggregation(str(calc["aggregation"])))
            if calc.get("datatype_customized") is True:
                calc_col.set("datatype-customized", "true")
            if "default_format" in calc:
                calc_col.set("default-format", str(calc["default_format"]))

            calc_cls = calc.get("class", "tableau")
            calc_tag = ET.SubElement(calc_col, "calculation")
            calc_tag.set("class", str(calc_cls))

            formula = calc.get("formula", "")
            if formula:
                if slug_to_id:
                    formula = resolve_formula_references(formula, slug_to_id)
                calc_tag.set("formula", formula)

            if "column" in calc:
                col_ref = str(calc["column"])
                col_slug = slugify(col_ref)
                if col_slug in slug_to_id:
                    col_ref = slug_to_id[col_slug]
                elif col_ref in slug_to_id:
                    col_ref = slug_to_id[col_ref]
                elif not col_ref.startswith("["):
                    col_ref = f"[{col_ref}]"
                calc_tag.set("column", col_ref)

            if calc.get("new_bin") is True or calc.get("new-bin") == "true" or calc_cls == "categorical-bin":
                calc_tag.set("new-bin", "true")

            if "decimals" in calc:
                calc_tag.set("decimals", str(calc["decimals"]))
            if "peg" in calc:
                calc_tag.set("peg", str(calc["peg"]))
            if "size_parameter" in calc or "size-parameter" in calc:
                param_ref = str(calc.get("size_parameter") or calc.get("size-parameter"))
                if slug_to_id and param_ref in slug_to_id:
                    param_ref = slug_to_id[param_ref]
                calc_tag.set("size-parameter", param_ref)

            bins_data = calc.get("bins")
            if isinstance(bins_data, dict):
                for b_name, b_members in bins_data.items():
                    b_elem = ET.SubElement(calc_tag, "bin")
                    b_elem.set("default-name", "false")
                    val_str = f'"{b_name}"' if not (str(b_name).startswith('"') and str(b_name).endswith('"')) else str(b_name)
                    b_elem.set("value", val_str)
                    for m in b_members:
                        v_elem = ET.SubElement(b_elem, "value")
                        m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                        v_elem.text = m_str

        # Column instances under datasource
        for ci in ds_data.get("column_instances", []):
            ci_elem = ET.SubElement(ds_elem, "column-instance")
            self._dict_to_elem(ci, ci_elem)

        return col_items, calc_items, slug_to_id

    def _build_groups_and_sets_elem(
        self,
        ds_data: Dict[str, Any],
        ds_elem: ET.Element,
        slug_to_id: Optional[Dict[str, str]] = None,
    ) -> None:
        groups_input = ds_data.get("groups", [])
        if isinstance(groups_input, dict):
            for g_slug, g_val in groups_input.items():
                g_elem = ET.SubElement(ds_elem, "group")
                g_name = g_val.get("label") or g_slug.replace("_", " ").title()
                g_elem.set("caption", g_name)
                g_id = g_val.get("id") or f"[{g_slug}]"
                if not g_id.startswith("["):
                    g_id = f"[{g_id}]"
                g_elem.set("name", g_id)
                target_f = g_val.get("field") or g_val.get("source_field", "")
                if slug_to_id and target_f:
                    f_slug = slugify(target_f)
                    if f_slug in slug_to_id:
                        target_f = slug_to_id[f_slug]
                    elif target_f in slug_to_id:
                        target_f = slug_to_id[target_f]
                    elif f"[{target_f}]" in slug_to_id:
                        target_f = slug_to_id[f"[{target_f}]"]
                if target_f and not target_f.startswith("["):
                    target_f = f"[{target_f}]"
                union_gf = ET.SubElement(g_elem, "groupfilter")
                union_gf.set("function", "union")
                for grp_label, members in g_val.get("groups", {}).items():
                    for m in members:
                        m_gf = ET.SubElement(union_gf, "groupfilter")
                        m_gf.set("function", "member")
                        if target_f:
                            m_gf.set("level", target_f)
                        m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                        m_gf.set("member", m_str)
        elif isinstance(groups_input, list):
            for g_data in groups_input:
                if isinstance(g_data, dict):
                    g_elem = ET.SubElement(ds_elem, "group")
                    self._dict_to_elem(g_data, g_elem)

        sets_input = ds_data.get("sets", {})
        if isinstance(sets_input, dict):
            for s_slug, s_val in sets_input.items():
                members = s_val.get("members", [])
                target_f = s_val.get("field") or s_val.get("dimension", "")
                if slug_to_id and target_f:
                    f_slug = slugify(target_f)
                    if f_slug in slug_to_id:
                        target_f = slug_to_id[f_slug]
                    elif target_f in slug_to_id:
                        target_f = slug_to_id[target_f]
                    elif f"[{target_f}]" in slug_to_id:
                        target_f = slug_to_id[f"[{target_f}]"]
                if target_f and not target_f.startswith("["):
                    target_f = f"[{target_f}]"
                s_elem = ET.SubElement(ds_elem, "group")
                s_id = s_val.get("id") or (f"[{s_val['label']}]" if "label" in s_val else (f"[{s_val['name']}]" if "name" in s_val and not s_val['name'].startswith('[') else s_val.get("name", f"[{s_slug}]")))
                if not s_id.startswith("["):
                    s_id = f"[{s_id}]"
                s_elem.set("name", s_id)
                caption = s_val.get("label") or s_val.get("caption") or s_slug.replace("_", " ").title()
                s_elem.set("caption", caption)
                s_elem.set("user:ui-builder", "filter-group")
                if not members:
                    gf = ET.SubElement(s_elem, "groupfilter")
                    gf.set("function", "empty-level")
                    if target_f:
                        gf.set("member", target_f)
                else:
                    union_gf = ET.SubElement(s_elem, "groupfilter")
                    union_gf.set("function", "union")
                    union_gf.set("user:ui-domain", "database")
                    union_gf.set("user:ui-enumeration", "inclusive")
                    union_gf.set("user:ui-marker", "enumerate")
                    for m in members:
                        m_gf = ET.SubElement(union_gf, "groupfilter")
                        m_gf.set("function", "member")
                        if target_f:
                            m_gf.set("level", target_f)
                        m_str = f'"{m}"' if not (str(m).startswith('"') and str(m).endswith('"')) else str(m)
                        m_gf.set("member", m_str)


    def _build_hierarchies_elem(
        self,
        ds_data: Dict[str, Any],
        ds_elem: ET.Element,
        slug_to_id: Optional[Dict[str, str]] = None,
    ) -> None:
        if "hierarchies" in ds_data:
            dp_parent = ET.SubElement(ds_elem, "drill-paths")
            h_input = ds_data["hierarchies"]
            h_items = []
            if isinstance(h_input, dict):
                for h_slug, h_val in h_input.items():
                    item = dict(h_val)
                    if "name" not in item:
                        item["name"] = item.get("label") or h_slug.replace("_", " ").title()
                    resolved_fields = []
                    for f in item.get("fields", []):
                        f_str = str(f)
                        if slug_to_id and slugify(f_str) in slug_to_id:
                            resolved_fields.append(slug_to_id[slugify(f_str)])
                        elif slug_to_id and f_str in slug_to_id:
                            resolved_fields.append(slug_to_id[f_str])
                        elif slug_to_id and f"[{f_str}]" in slug_to_id:
                            resolved_fields.append(slug_to_id[f"[{f_str}]"])
                        elif not f_str.startswith("["):
                            resolved_fields.append(f"[{f_str}]")
                        else:
                            resolved_fields.append(f_str)
                    item["fields"] = resolved_fields
                    h_items.append(item)
            elif isinstance(h_input, list):
                h_items = h_input
            for h in h_items:
                dp = ET.SubElement(dp_parent, "drill-path")
                if "name" in h:
                    dp.set("name", str(h["name"]))
                for f in h.get("fields", []):
                    f_elem = ET.SubElement(dp, "field")
                    f_elem.text = str(f)

    def _build_folders_elem(
        self,
        ds_data: Dict[str, Any],
        ds_elem: ET.Element,
        col_items: List[Dict[str, Any]],
        calc_items: List[Dict[str, Any]],
    ) -> bool:
        has_field_folders = any("folder" in col for col in col_items) or any("folder" in calc for calc in calc_items)
        if has_field_folders or (isinstance(ds_data.get("folders"), list) and ds_data["folders"] and isinstance(ds_data["folders"][0], str)):
            folder_order = ds_data.get("folders") if (isinstance(ds_data.get("folders"), list) and ds_data["folders"] and isinstance(ds_data["folders"][0], str)) else []
            folder_map: Dict[str, List[str]] = {}
            for f_name in folder_order:
                folder_map[f_name] = []
            for col in col_items:
                f = col.get("folder")
                if f:
                    folder_map.setdefault(f, []).append(col["name"])
            for calc in calc_items:
                f = calc.get("folder")
                if f:
                    folder_map.setdefault(f, []).append(calc["name"])

            non_empty_folders = {k: v for k, v in folder_map.items() if v}
            if non_empty_folders:
                fc_elem = ET.SubElement(ds_elem, "folders-common")
                for f_name, members in non_empty_folders.items():
                    f_elem = ET.SubElement(fc_elem, "folder")
                    f_elem.set("name", f_name)
                    for m in members:
                        fi = ET.SubElement(f_elem, "folder-item")
                        fi.set("name", m)
                        fi.set("type", "field")
        elif "folders" in ds_data and isinstance(ds_data["folders"], list):
            fc_elem = None
            for f_data in ds_data["folders"]:
                if isinstance(f_data, dict):
                    if fc_elem is None:
                        fc_elem = ET.SubElement(ds_elem, "folders-common")
                    f_elem = ET.SubElement(fc_elem, "folder")
                    cleaned = dict(f_data)
                    self._dict_to_elem(cleaned, f_elem)
        return has_field_folders

    def _build_extract_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        if "extract" in ds_data:
            ext_data = ds_data["extract"]
            ext_elem = ET.SubElement(ds_elem, "extract")
            if isinstance(ext_data, dict) and ("attrib" in ext_data or "children" in ext_data or "tag" in ext_data):
                self._dict_to_elem(ext_data, ext_elem)
            elif isinstance(ext_data, dict):
                ext_elem.set("enabled", "true" if ext_data.get("enabled", True) else "false")
                if "units" in ext_data:
                    ext_elem.set("units", str(ext_data["units"]))
                if "count" in ext_data:
                    ext_elem.set("count", str(ext_data["count"]))
                if "database" in ext_data or "dbname" in ext_data:
                    c_elem = ET.SubElement(ext_elem, "connection")
                    c_elem.set("class", "hyper")
                    c_elem.set("dbname", ext_data.get("database") or ext_data.get("dbname"))
                    c_elem.set("default-settings", "yes")

            if "object-id" not in ext_elem.attrib:
                ext_elem.set("object-id", "")
            if "enabled" not in ext_elem.attrib:
                ext_elem.set("enabled", "true")
            if "units" not in ext_elem.attrib:
                ext_elem.set("units", "records")
            if "count" not in ext_elem.attrib:
                ext_elem.set("count", "-1")
            ext_elem.attrib.pop("user-specific", None)
            for c in ext_elem.findall(".//connection"):
                if "username" not in c.attrib:
                    c.set("username", "")

    def _build_layout_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element, has_field_folders: bool) -> None:
        if "layout" in ds_data:
            l_elem = ET.SubElement(ds_elem, "layout")
            self._dict_to_elem(ds_data["layout"], l_elem)
            l_elem.attrib.pop("dim-percentage", None)
            l_elem.attrib.pop("measure-percentage", None)
            l_elem.attrib.pop("user-set-layout", None)
        elif has_field_folders or (isinstance(ds_data.get("folders"), list) and ds_data["folders"]):
            l_elem = ET.SubElement(ds_elem, "layout")
            l_elem.set("dim-ordering", "alphabetic")
            l_elem.set("measure-ordering", "alphabetic")
            l_elem.set("show-structure", "false")

    def _build_date_options_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        date_opts = ds_data.get("date_options") or ds_data.get("date-options")
        if date_opts and isinstance(date_opts, dict):
            do_elem = ET.SubElement(ds_elem, "date-options")
            for k, v in date_opts.items():
                attr_name = k.replace("_", "-")
                do_elem.set(attr_name, str(v))

    def _build_datasource_dependencies_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        if "parameters" in ds_data:
            params_input = ds_data["parameters"]
            if isinstance(params_input, dict):
                params_list = []
                for k, v in params_input.items():
                    if isinstance(v, dict):
                        item = dict(v)
                        if "name" not in item:
                            item["name"] = item.get("id") or (f"[{k}]" if not str(k).startswith("[") else str(k))
                        if "caption" not in item and "label" in item:
                            item["caption"] = item["label"]
                        params_list.append(item)
                    elif isinstance(v, (str, int, float, bool)):
                        params_list.append({"name": f"[{k}]", "caption": k.replace("_", " ").title(), "value": v})
            else:
                params_list = params_input

            if params_list:
                dep_elem = ET.SubElement(ds_elem, "datasource-dependencies")
                dep_elem.set("datasource", "Parameters")
                for p in params_list:
                    self._build_parameter_column_elem(p, dep_elem)

    def _build_filters_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        filters_input = ds_data.get("filters", {})
        if isinstance(filters_input, dict):
            for f_slug, f_val in filters_input.items():
                flt_elem = ET.SubElement(ds_elem, "filter")
                flt_elem.set("class", "categorical")
                target_f = f_val.get("field", "")
                if target_f and not target_f.startswith("["):
                    target_f = f"[{target_f}]"
                flt_elem.set("column", target_f)
                if "formula" in f_val:
                    flt_elem.set("formula", f_val["formula"])
                if "values" in f_val and isinstance(f_val["values"], list):
                    behavior = f_val.get("behavior", "include")
                    values = f_val["values"]
                    if behavior == "exclude":
                        root_gf = ET.SubElement(flt_elem, "groupfilter")
                        root_gf.set("function", "except")
                        root_gf.set("user:ui-domain", "relevant")
                        root_gf.set("user:ui-enumeration", "exclusive")
                        root_gf.set("user:ui-marker", "enumerate")
                        lvl_gf = ET.SubElement(root_gf, "groupfilter")
                        lvl_gf.set("function", "level-members")
                        lvl_gf.set("level", target_f)
                        union_gf = ET.SubElement(root_gf, "groupfilter")
                        union_gf.set("function", "union")
                        for v in values:
                            v_elem = ET.SubElement(union_gf, "groupfilter")
                            v_elem.set("function", "member")
                            v_elem.set("level", target_f)
                            v_str = f'"{v}"' if not (isinstance(v, str) and v.startswith('"')) else v
                            v_elem.set("member", v_str)
                    else:
                        root_gf = ET.SubElement(flt_elem, "groupfilter")
                        root_gf.set("function", "union")
                        root_gf.set("user:ui-domain", "database")
                        root_gf.set("user:ui-enumeration", "inclusive")
                        root_gf.set("user:ui-marker", "enumerate")
                        for v in values:
                            v_elem = ET.SubElement(root_gf, "groupfilter")
                            v_elem.set("function", "member")
                            v_elem.set("level", target_f)
                            v_str = f'"{v}"' if not (isinstance(v, str) and v.startswith('"')) else v
                            v_elem.set("member", v_str)

    def _build_object_graph_elem(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        if "object_graph" in ds_data:
            og_elem = ET.SubElement(ds_elem, "object-graph")
            self._dict_to_elem(ds_data["object_graph"], og_elem)
        elif "model" in ds_data and "tables" in ds_data["model"] and len(ds_data["model"]["tables"]) > 1:
            nc_name = getattr(self, "_current_nc_name", "main")
            self._synthesize_object_graph(ds_data["model"], nc_name, ds_elem)

    def _build_physical_relation(
        self,
        ps: Dict[str, Any],
        name: str,
        nc_name: str,
        parent: ET.Element,
        default_schema: Optional[str] = None,
    ) -> ET.Element:
        """Build a single table, custom SQL, or physical join relation element."""
        rel_type = ps.get("type", "table")
        if rel_type == "join":
            join_elem = ET.SubElement(parent, "relation")
            join_elem.set("type", "join")
            join_elem.set("join", ps.get("join_type", "inner"))

            clause = ET.SubElement(join_elem, "clause")
            clause.set("type", "join")
            expr = ET.SubElement(clause, "expression")
            expr.set("op", ps.get("operator", "="))

            left_info = ps.get("left", {})
            right_info = ps.get("right", {})
            left_tbl = left_info.get("table_name", f"{name}_left")
            right_tbl = right_info.get("table_name", f"{name}_right")

            left_field = str(ps.get("on_left", "")).strip('"').strip("'")
            if "." not in left_field:
                left_field = f"[{left_tbl}].[{left_field.strip('[]')}]"
            elif not left_field.startswith("["):
                left_field = f"[{left_field}]"

            right_field = str(ps.get("on_right", "")).strip('"').strip("'")
            if "." not in right_field:
                right_field = f"[{right_tbl}].[{right_field.strip('[]')}]"
            elif not right_field.startswith("["):
                right_field = f"[{right_field}]"

            ET.SubElement(expr, "expression").set("op", left_field)
            ET.SubElement(expr, "expression").set("op", right_field)

            self._build_physical_relation(left_info, left_tbl, nc_name, join_elem, default_schema)
            self._build_physical_relation(right_info, right_tbl, nc_name, join_elem, default_schema)
            return join_elem

        elif rel_type == "custom_sql":
            rel_elem = ET.SubElement(parent, "relation")
            rel_elem.set("connection", nc_name)
            rel_elem.set("name", name)
            rel_elem.set("type", "text")
            rel_elem.text = ps.get("query", "")
            return rel_elem

        else:
            rel_elem = ET.SubElement(parent, "relation")
            rel_elem.set("connection", nc_name)
            rel_elem.set("name", name)
            rel_elem.set("type", "table")
            t_name = ps.get("table_name", name)
            s_name = ps.get("schema", default_schema)
            rel_elem.set("table", f"[{s_name}].[{t_name}]" if s_name else f"[{t_name}]")
            return rel_elem

    def _synthesize_object_graph(self, model: Dict[str, Any], nc_name: str, parent: ET.Element) -> None:
        """Synthesize Tableau 2020.2+ <object-graph> for multi-table logical models."""
        tables_map = model.get("tables", {})
        relationships_list = model.get("relationships", [])

        if not tables_map:
            return

        logger.debug("Synthesizing <object-graph> for %d tables and %d relationships", len(tables_map), len(relationships_list))
        og_elem = ET.SubElement(parent, "object-graph")
        objects_elem = ET.SubElement(og_elem, "objects")

        for t_slug, t_info in tables_map.items():
            obj_elem = ET.SubElement(objects_elem, "object")
            obj_elem.set("id", t_slug)
            obj_elem.set("caption", t_info.get("label") or t_slug.replace("_", " ").title())

            props_elem = ET.SubElement(obj_elem, "properties")
            props_elem.set("context", "")

            ps = t_info.get("physical_structure", {})
            self._build_physical_relation(ps, t_slug, nc_name, props_elem, ps.get("schema"))

        if relationships_list:
            rels_elem = ET.SubElement(og_elem, "relationships")
            for r in relationships_list:
                rel_item = ET.SubElement(rels_elem, "relationship")

                expr_elem = ET.SubElement(rel_item, "expression")
                expr_elem.set("op", r.get("operator", "="))

                left_tbl = r.get("left_table", "")
                right_tbl = r.get("right_table", "")
                left_f = r.get("on_left", "").strip("[]")
                right_f = r.get("on_right", "").strip("[]")

                if "." not in left_f:
                    left_f = f"[{left_tbl}].[{left_f}]"
                elif not left_f.startswith("["):
                    left_f = f"[{left_f}]"

                if "." not in right_f:
                    right_f = f"[{right_tbl}].[{right_f}]"
                elif not right_f.startswith("["):
                    right_f = f"[{right_f}]"

                ET.SubElement(expr_elem, "expression").set("op", left_f)
                ET.SubElement(expr_elem, "expression").set("op", right_f)

                first_ep = ET.SubElement(rel_item, "first-end-point")
                first_ep.set("object-id", r.get("left_table", ""))

                second_ep = ET.SubElement(rel_item, "second-end-point")
                second_ep.set("object-id", r.get("right_table", ""))

                card = str(r.get("cardinality", "many_to_one")).lower().replace("-", "_")
                if card in ("one_to_many", "one_to_one"):
                    first_ep.set("unique-key", "true")
                if card in ("many_to_one", "one_to_one"):
                    second_ep.set("unique-key", "true")

    def _synthesize_metadata_records(self, raw_cols: Any, parent_conn: ET.Element, default_table: str) -> None:
        """Synthesize Tableau <metadata-records> for offline column introspection."""
        if not raw_cols:
            return

        logger.debug("Synthesizing <metadata-records> for offline introspection")
        mr_elem = ET.SubElement(parent_conn, "metadata-records")
        col_items = []
        if isinstance(raw_cols, dict):
            for k in sorted(raw_cols.keys()):
                col_items.append((k, raw_cols[k]))
        elif isinstance(raw_cols, list):
            for item in raw_cols:
                col_items.append((item.get("name", "").strip("[]"), item))

        for idx, (slug, c_spec) in enumerate(col_items):
            dt = str(c_spec.get("data_type", "string")).lower()
            rem_type, loc_type, def_agg = TABLEAU_TYPE_MAP.get(dt, ("129", "string", "Count"))
            rem_name = c_spec.get("remote_name") or slug
            tbl_target = c_spec.get("table") or default_table

            rec = ET.SubElement(mr_elem, "metadata-record")
            rec.set("class", "column")
            ET.SubElement(rec, "remote-name").text = rem_name
            ET.SubElement(rec, "remote-type").text = rem_type
            ET.SubElement(rec, "local-name").text = f"[{slug}]"
            ET.SubElement(rec, "parent-name").text = f"[{tbl_target}]"
            ET.SubElement(rec, "remote-alias").text = rem_name
            ET.SubElement(rec, "ordinal").text = str(idx)
            ET.SubElement(rec, "local-type").text = loc_type
            ET.SubElement(rec, "aggregation").text = normalize_slug_to_aggregation(str(c_spec.get("aggregation", def_agg)))
            ET.SubElement(rec, "contains-null").text = "true"


class DatasourceCompiler(DatasourceCompilerMixin):
    """Dedicated compiler for Tableau Data Sources (.tds / .tdsx)."""

    def __init__(self, input_dir: str):
        self.input_dir = input_dir

    def compile(self) -> str:
        """Compile directory or single YAML spec into canonical .tds XML string."""
        if os.path.isfile(self.input_dir):
            return self._pack_standalone_datasource(self.input_dir)
        ds_standalone_path = os.path.join(self.input_dir, "datasource.yaml")
        if os.path.exists(ds_standalone_path):
            return self._pack_standalone_datasource(ds_standalone_path)
        raise FileNotFoundError(
            f"Directory '{self.input_dir}' must contain 'datasource.yaml' for DatasourceCompiler."
        )

    def _dict_to_elem(self, d: Dict[str, Any], parent: ET.Element) -> None:
        from .workbook import dict_to_elem
        dict_to_elem(d, parent)

    def _build_parameter_column_elem(self, param: Any, parent: ET.Element) -> ET.Element:
        from .calculation import CalculationCompilerMixin
        return CalculationCompilerMixin()._build_parameter_column_elem(param, parent)
