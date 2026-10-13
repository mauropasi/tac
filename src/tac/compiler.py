"""Tableau Compiler: Compiles modular YAML specifications into valid, deterministic .twb and .tds files."""

import os
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from .yaml_codec import load_yaml
from .xml_normalizer import to_canonical_xml_string, normalize_uuid
from .validator import validate_datasource
from .logger import get_logger

logger = get_logger()

# Tableau Type Mapping: (remote_type_int, local_type_str, default_agg_str)
TABLEAU_TYPE_MAP = {
    "string": ("129", "string", "Count"),
    "integer": ("20", "integer", "Sum"),
    "int": ("20", "integer", "Sum"),
    "real": ("5", "real", "Sum"),
    "float": ("5", "real", "Sum"),
    "number": ("5", "real", "Sum"),
    "date": ("7", "date", "Year"),
    "datetime": ("135", "datetime", "Year"),
    "boolean": ("11", "boolean", "Count"),
    "bool": ("11", "boolean", "Count"),
}


def resolve_formula_references(formula: str, slug_to_id: Dict[str, str]) -> str:
    """Safely replace [slug] with target_id in formula without modifying comments or string literals.
    
    Tokens are scanned to distinguish line/block comments (//, /* */),
    string literals ('...', "..."), and bracketed field identifier tokens ([identifier]).
    """
    if not formula or not slug_to_id:
        return formula

    pattern = re.compile(r"(//[^\n]*|/\*[\s\S]*?\*/|'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"|\[[^\]]+\])")

    def replacer(match):
        token = match.group(0)
        # Comments and string literals: leave untouched
        if token.startswith(("//", "/*", "'", '"')):
            return token
        inner = token[1:-1]
        if inner in slug_to_id:
            target = slug_to_id[inner]
            return target if target.startswith("[") else f"[{target}]"
        return token

    return pattern.sub(replacer, formula)


class TableauCompiler:
    """Compiles modular YAML specifications into Tableau .twb or .tds XML."""

    def __init__(self, input_dir: str):
        self.input_dir = input_dir
        self._zone_id_counter = 1

    def compile(self) -> str:
        """Compile directory or single YAML spec into canonical Tableau XML string."""
        if os.path.isfile(self.input_dir):
            return self._pack_standalone_datasource(self.input_dir)

        wb_meta_path = os.path.join(self.input_dir, "workbook.yaml")
        ds_standalone_path = os.path.join(self.input_dir, "datasource.yaml")

        if os.path.exists(wb_meta_path):
            return self._pack_workbook(wb_meta_path)
        elif os.path.exists(ds_standalone_path):
            return self._pack_standalone_datasource(ds_standalone_path)
        else:
            raise FileNotFoundError(
                f"Directory '{self.input_dir}' must contain either 'workbook.yaml' or 'datasource.yaml'."
            )

    def _pack_workbook(self, wb_meta_path: str) -> str:
        with open(wb_meta_path, "r", encoding="utf-8") as f:
            wb_meta = load_yaml(f.read())

        root = ET.Element("workbook")
        root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        root.set("version", str(wb_meta.get("version", "18.1")))
        if "original_version" in wb_meta:
            root.set("original-version", str(wb_meta["original_version"]))
        root.set("source-build", str(wb_meta.get("source_build") or "2026.2.0 (20262.26.0101.0000)"))
        if "source_platform" in wb_meta:
            root.set("source-platform", str(wb_meta["source_platform"]))
        if "xml_base" in wb_meta:
            root.set("xml:base", str(wb_meta["xml_base"]))

        # 1. Manifest
        manifest_tags = wb_meta.get("change_manifest", [])
        if manifest_tags:
            manifest_elem = ET.SubElement(root, "document-format-change-manifest")
            for tag in manifest_tags:
                ET.SubElement(manifest_elem, tag)

        # 2. Preferences
        if "preferences" in wb_meta:
            pref_elem = ET.SubElement(root, "preferences")
            self._dict_to_elem(wb_meta["preferences"], pref_elem)

        # 3. Style-theme
        if "style_theme" in wb_meta:
            st_elem = ET.SubElement(root, "style-theme")
            st_elem.set("name", str(wb_meta["style_theme"]))

        # 4. Datasources & Parameters
        datasources_elem = ET.SubElement(root, "datasources")
        ds_dir = os.path.join(self.input_dir, "datasources")
        
        # Collect sheet and dashboard names for windows section
        sheet_names = []
        dashboard_names = []

        if os.path.exists(ds_dir):
            ds_files = sorted(os.listdir(ds_dir))
            # Put parameters datasource first (Tableau native order)
            params_file = os.path.join(ds_dir, "parameters.yaml")
            if os.path.exists(params_file):
                with open(params_file, "r", encoding="utf-8") as f:
                    params_data = load_yaml(f.read())
                    self._build_parameters_datasource(params_data, datasources_elem)

            # Regular datasources next
            regular_files = [f for f in ds_files if f.endswith(".yaml") and f != "parameters.yaml"]
            for f_name in regular_files:
                with open(os.path.join(ds_dir, f_name), "r", encoding="utf-8") as f:
                    ds_data = load_yaml(f.read())
                    self._build_datasource_elem(ds_data, datasources_elem)

        # 5. Actions (dashboard and worksheet interactive filters)
        if "actions" in wb_meta:
            act_elem = ET.SubElement(root, "actions")
            self._dict_to_elem(wb_meta["actions"], act_elem)

        # 6. Worksheets
        worksheets_elem = ET.SubElement(root, "worksheets")
        ws_dir = os.path.join(self.input_dir, "worksheets")
        if os.path.exists(ws_dir):
            for f_name in sorted(os.listdir(ws_dir)):
                if f_name.endswith(".yaml"):
                    with open(os.path.join(ws_dir, f_name), "r", encoding="utf-8") as f:
                        ws_data = load_yaml(f.read())
                        ws_elem = self._build_worksheet_elem(ws_data, worksheets_elem)
                        sheet_names.append(ws_data.get("name", "Sheet"))

        # 5. Dashboards
        dash_dir = os.path.join(self.input_dir, "dashboards")
        dashboard_data_list = []
        if os.path.exists(dash_dir):
            dash_files = [f for f in sorted(os.listdir(dash_dir)) if f.endswith(".yaml")]
            if dash_files:
                dashboards_elem = ET.SubElement(root, "dashboards")
                for f_name in dash_files:
                    with open(os.path.join(dash_dir, f_name), "r", encoding="utf-8") as f:
                        dash_data = load_yaml(f.read())
                        self._build_dashboard_elem(dash_data, dashboards_elem)
                        d_name = dash_data.get("name", "Dashboard")
                        dashboard_names.append(d_name)
                        dashboard_data_list.append((d_name, dash_data))

        # 6. Windows (Viewpoints and tabs)
        windows_elem = ET.SubElement(root, "windows")
        if "windows" in wb_meta and isinstance(wb_meta["windows"], list):
            for w_data in wb_meta["windows"]:
                w_elem = ET.SubElement(windows_elem, "window")
                self._dict_to_elem(w_data, w_elem)
        else:
            # Map embedded sheets for each dashboard
            dash_sheets_map = {}
            for d_name, d_data in dashboard_data_list:
                dash_sheets_map[d_name] = self._extract_sheets_from_layout(d_data.get("layout", {}), sheet_names)

            for s_name in sheet_names:
                w_elem = ET.SubElement(windows_elem, "window")
                w_elem.set("class", "worksheet")
                w_elem.set("name", s_name)
            for d_name in dashboard_names:
                w_elem = ET.SubElement(windows_elem, "window")
                w_elem.set("class", "dashboard")
                w_elem.set("name", d_name)
                vp_elem = ET.SubElement(w_elem, "viewpoints")
                for ref_sheet in dash_sheets_map.get(d_name, []):
                    v = ET.SubElement(vp_elem, "viewpoint")
                    v.set("name", ref_sheet)
                    z = ET.SubElement(v, "zoom")
                    z.set("type", "entire-view")

        # 7. External (shapes and images)
        if "external" in wb_meta:
            ext_elem = ET.SubElement(root, "external")
            self._dict_to_elem(wb_meta["external"], ext_elem)

        return to_canonical_xml_string(root)

    def _pack_standalone_datasource(self, ds_path: str) -> str:
        with open(ds_path, "r", encoding="utf-8") as f:
            ds_data = load_yaml(f.read())

        root = ET.Element("datasource")
        root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        # Modern Tableau TDS XML standard engine version
        root.set("version", "18.1")
        if "formatted_name" in ds_data:
            root.set("formatted-name", ds_data["formatted_name"])
        elif "label" in ds_data:
            root.set("formatted-name", ds_data["label"])
        elif "name" in ds_data:
            root.set("formatted-name", ds_data["name"])
        root.set("inline", "true")

        self._populate_datasource(ds_data, root, is_standalone=True)
        return to_canonical_xml_string(root)

    def _build_datasource_elem(self, ds_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        ds_elem = ET.SubElement(parent, "datasource")
        if "name" in ds_data:
            ds_elem.set("name", ds_data["name"])
        if "caption" in ds_data:
            ds_elem.set("caption", ds_data["caption"])
        if ds_data.get("inline", True):
            ds_elem.set("inline", "true")
        if "version" in ds_data:
            ds_elem.set("version", str(ds_data["version"]))

        self._populate_datasource(ds_data, ds_elem, is_standalone=False)
        return ds_elem

    def _populate_datasource(self, ds_data: Dict[str, Any], ds_elem: ET.Element, is_standalone: bool = False) -> None:
        val_errors = validate_datasource(ds_data)
        if val_errors:
            raise ValueError(f"Datasource '{ds_data.get('name', 'unnamed')}' validation error: {'; '.join(val_errors)}")

        # 0. Document Format Change Manifest (required for modern multi-table / object-model features)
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

        # Connection
        if "connection" in ds_data:
            conn_data = ds_data["connection"]
            conn_elem = ET.SubElement(ds_elem, "connection")
            if "class" not in conn_data and "type" in conn_data:
                # High-level DSL connection specification
                conn_type = conn_data["type"]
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
                for attr, field in [("server", "server"), ("dbname", "database"), ("schema", "schema"), ("warehouse", "warehouse")]:
                    if field in conn_data:
                        inner.set(attr, str(conn_data[field]))

                # Synthesize relation and model topology
                if "model" in ds_data and "tables" in ds_data["model"]:
                    tables_map = ds_data["model"]["tables"]
                    first_tbl_slug = list(tables_map.keys())[0] if tables_map else "relation_1"

                    default_schema = conn_data.get("schema")
                    if len(tables_map) <= 1:
                        # Single-table model
                        first_tbl_info = tables_map.get(first_tbl_slug, {})
                        ps = first_tbl_info.get("physical_structure", {})
                        self._build_physical_relation(ps, first_tbl_slug, nc_name, conn_elem, default_schema)
                    else:
                        # Multi-table collection relation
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

                    # Synthesize <metadata-records> if not provided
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

        # Standard Columns (supports both dictionary of slugs and legacy list format)
        cols_input = ds_data.get("columns", [])
        col_items = []
        if isinstance(cols_input, dict):
            for slug, col in cols_input.items():
                item = dict(col)
                item["slug"] = slug
                if "name" not in item:
                    if "id" in item:
                        item["name"] = str(item["id"])
                    elif "remote_name" in item and str(item["remote_name"]).startswith("["):
                        item["name"] = item["remote_name"]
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

        # Aliases
        if ds_data.get("aliases"):
            aliases_elem = ET.SubElement(ds_elem, "aliases")
            aliases_elem.set("enabled", "yes")

        for col in col_items:
            col_name = str(col.get("name", ""))
            col_dt = str(col.get("datatype", col.get("data_type", ""))).lower()
            if col_dt == "table" or "__tableau_internal_object_id__" in col_name:
                continue

            col_elem = ET.SubElement(ds_elem, "column")
            for attr in ["caption", "datatype", "name", "role", "type"]:
                if attr in col:
                    col_elem.set(attr, str(col[attr]))
            if col.get("hidden") is True or col.get("hidden") == "true":
                col_elem.set("hidden", "true")
            if "aggregation" in col:
                col_elem.set("aggregation", str(col["aggregation"]))
            if col.get("datatype_customized") is True:
                col_elem.set("datatype-customized", "true")
            if "default_format" in col:
                col_elem.set("default-format", str(col["default_format"]))
            if "geographic_role" in col:
                col_elem.set("semantic-role", str(col["geographic_role"]))
            if "aliases" in col:
                aliases_elem = ET.SubElement(col_elem, "aliases")
                for k, v in sorted(col["aliases"].items()):
                    a_elem = ET.SubElement(aliases_elem, "alias")
                    k_str = f'"{k}"' if not (str(k).startswith('"') and str(k).endswith('"')) else str(k)
                    a_elem.set("key", k_str)
                    a_elem.set("value", str(v))

        # Calculations (supports both dictionary of slugs and legacy list format)
        calcs_input = ds_data.get("calculations")
        calc_items = []
        slug_to_id = {}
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

        for calc in calc_items:
            calc_col = ET.SubElement(ds_elem, "column")

            # Name and Caption
            if "name" in calc:
                calc_col.set("name", str(calc["name"]))
            if "caption" in calc:
                calc_col.set("caption", str(calc["caption"]))

            # Datatype with default fallback
            datatype = calc.get("datatype", "real")
            calc_col.set("datatype", str(datatype))

            # Role with default fallback
            role = calc.get("role")
            if not role:
                role = "measure" if datatype in ("real", "integer", "boolean") else "dimension"
            calc_col.set("role", str(role))

            # Type with default fallback
            col_type = calc.get("type")
            if not col_type:
                col_type = "quantitative" if role == "measure" else "nominal"
            calc_col.set("type", str(col_type))

            if calc.get("hidden") is True or calc.get("hidden") == "true":
                calc_col.set("hidden", "true")
            if "aggregation" in calc:
                calc_col.set("aggregation", str(calc["aggregation"]))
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
                if not col_ref.startswith("["):
                    col_ref = f"[{col_ref}]"
                calc_tag.set("column", col_ref)

        # Column instances under datasource
        for ci in ds_data.get("column_instances", []):
            ci_elem = ET.SubElement(ds_elem, "column-instance")
            self._dict_to_elem(ci, ci_elem)

        # Groups (supports dictionary of groups or raw list)
        groups_input = ds_data.get("groups", [])
        if isinstance(groups_input, dict):
            for g_slug, g_val in groups_input.items():
                g_elem = ET.SubElement(ds_elem, "group")
                g_name = g_val.get("label") or g_slug.replace("_", " ").title()
                g_elem.set("caption", g_name)
                g_elem.set("name", f"[{g_slug}]")
                target_f = g_val.get("field") or g_val.get("source_field", "")
                if target_f and not target_f.startswith("["):
                    target_f = f"[{target_f}]"
                for k_grp, members in g_val.get("groups", {}).items():
                    sub_grp = ET.SubElement(g_elem, "group-item")
                    sub_grp.set("name", k_grp)
                    for m in members:
                        m_elem = ET.SubElement(sub_grp, "member")
                        m_elem.set("value", str(m))
        elif isinstance(groups_input, list):
            for g_data in groups_input:
                if isinstance(g_data, dict):
                    g_elem = ET.SubElement(ds_elem, "group")
                    self._dict_to_elem(g_data, g_elem)

        # Sets (supports dictionary of sets)
        sets_input = ds_data.get("sets", {})
        if isinstance(sets_input, dict):
            for s_slug, s_val in sets_input.items():
                s_elem = ET.SubElement(ds_elem, "group")
                s_elem.set("name", f"[{s_slug}]")
                s_elem.set("caption", s_val.get("label", s_slug.replace("_", " ").title()))
                s_elem.set("user:ui-builder", "filter-group")
                target_f = s_val.get("field") or s_val.get("dimension", "")
                if target_f and not target_f.startswith("["):
                    target_f = f"[{target_f}]"
                s_elem.set("field", target_f)
                for m in s_val.get("members", []):
                    m_elem = ET.SubElement(s_elem, "member")
                    m_elem.set("value", str(m))

        # Filters (supports dictionary of filters)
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

        # Drill-paths / Hierarchies
        if "hierarchies" in ds_data:
            dp_parent = ET.SubElement(ds_elem, "drill-paths")
            h_input = ds_data["hierarchies"]
            h_items = []
            if isinstance(h_input, dict):
                for h_slug, h_val in h_input.items():
                    item = dict(h_val)
                    if "name" not in item:
                        item["name"] = item.get("label") or h_slug.replace("_", " ").title()
                    item["fields"] = [f if str(f).startswith("[") else f"[{f}]" for f in item.get("fields", [])]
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

        # Folders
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

            for f_name, members in folder_map.items():
                if members:
                    f_elem = ET.SubElement(ds_elem, "folder")
                    f_elem.set("name", f_name)
                    for m in members:
                        fi = ET.SubElement(f_elem, "folder-item")
                        fi.set("name", m)
                        fi.set("type", "field")
        elif "folders" in ds_data and isinstance(ds_data["folders"], list):
            for f_data in ds_data["folders"]:
                if isinstance(f_data, dict):
                    f_elem = ET.SubElement(ds_elem, "folder")
                    self._dict_to_elem(f_data, f_elem)

        # Extract
        if "extract" in ds_data:
            ext_elem = ET.SubElement(ds_elem, "extract")
            self._dict_to_elem(ds_data["extract"], ext_elem)
            if "object-id" in ext_elem.attrib:
                del ext_elem.attrib["object-id"]

        # Layout
        if "layout" in ds_data:
            l_elem = ET.SubElement(ds_elem, "layout")
            self._dict_to_elem(ds_data["layout"], l_elem)
            if "dim-percentage" not in l_elem.attrib:
                l_elem.set("dim-percentage", "0.65")
            if "measure-percentage" not in l_elem.attrib:
                l_elem.set("measure-percentage", "0.35")
        elif has_field_folders or (isinstance(ds_data.get("folders"), list) and ds_data["folders"]):
            l_elem = ET.SubElement(ds_elem, "layout")
            l_elem.set("dim-ordering", "alphabetic")
            l_elem.set("measure-ordering", "alphabetic")
            l_elem.set("dim-percentage", "0.65")
            l_elem.set("measure-percentage", "0.35")
            l_elem.set("show-structure", "false")

        # Style
        if "style" in ds_data:
            s_elem = ET.SubElement(ds_elem, "style")
            self._dict_to_elem(ds_data["style"], s_elem)

        # Semantic values
        if "semantic_values" in ds_data:
            sem_elem = ET.SubElement(ds_elem, "semantic-values")
            self._dict_to_elem(ds_data["semantic_values"], sem_elem)

        # Date options
        date_opts = ds_data.get("date_options") or ds_data.get("date-options")
        if date_opts and isinstance(date_opts, dict):
            do_elem = ET.SubElement(ds_elem, "date-options")
            for k, v in date_opts.items():
                attr_name = k.replace("_", "-")
                do_elem.set(attr_name, str(v))

        # Object Graph
        if "object_graph" in ds_data:
            og_elem = ET.SubElement(ds_elem, "object-graph")
            self._dict_to_elem(ds_data["object_graph"], og_elem)
        elif "model" in ds_data and "tables" in ds_data["model"] and len(ds_data["model"]["tables"]) > 1:
            nc_name = getattr(self, "_current_nc_name", "main")
            self._synthesize_object_graph(ds_data["model"], nc_name, ds_elem)

        # Data Source Tree
        if "data_source_tree" in ds_data:
            dst_elem = ET.SubElement(ds_elem, "data-source-tree")
            self._dict_to_elem(ds_data["data_source_tree"], dst_elem)

        # Parameters note for standalone .tds
        if "parameters" in ds_data:
            logger.warning(
                "Datasource '%s' defines parameters. Note that standalone Tableau .tds files do not embed parameters (parameters are scoped to .twb workbooks in Tableau).",
                ds_data.get("name", "datasource"),
            )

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

            left_field = ps.get("on_left", "")
            if "." not in left_field:
                left_field = f"[{left_tbl}].[{left_field.strip('[]')}]"
            elif not left_field.startswith("["):
                left_field = f"[{left_field}]"

            right_field = ps.get("on_right", "")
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

                clause_elem = ET.SubElement(rel_item, "clause")
                clause_elem.set("type", "join")
                expr_elem = ET.SubElement(clause_elem, "expression")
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
            ET.SubElement(rec, "aggregation").text = str(c_spec.get("aggregation", def_agg)).title()
            ET.SubElement(rec, "contains-null").text = "true"


    def _build_parameters_datasource(self, params_data: Dict[str, Any], parent: ET.Element) -> None:
        p_elem = ET.SubElement(parent, "datasource")
        p_elem.set("hasconnection", "false")
        p_elem.set("inline", "true")
        p_elem.set("name", "Parameters")
        if "version" in params_data:
            p_elem.set("version", str(params_data["version"]))
        aliases_elem = ET.SubElement(p_elem, "aliases")
        aliases_elem.set("enabled", "yes")

        for param in params_data.get("parameters", []):
            col = ET.SubElement(p_elem, "column")
            for attr in ["caption", "datatype", "name", "param_domain_type", "role", "type", "value"]:
                xml_attr = "param-domain-type" if attr == "param_domain_type" else attr
                if attr in param:
                    col.set(xml_attr, str(param[attr]))

            # Sequence 1: Calculation (when formula is defined)
            if "formula" in param:
                c_elem = ET.SubElement(col, "calculation")
                c_elem.set("class", "tableau")
                c_elem.set("formula", str(param["formula"]))

            # Sequence 2: Aliases
            if "aliases" in param:
                a_parent = ET.SubElement(col, "aliases")
                for k, v in param["aliases"].items():
                    a_elem = ET.SubElement(a_parent, "alias")
                    a_elem.set("key", str(k))
                    a_elem.set("value", str(v))

            # Sequence 3: Choice (members or range)
            if "allowable_values" in param:
                m_elem = ET.SubElement(col, "members")
                for val in param["allowable_values"]:
                    mem = ET.SubElement(m_elem, "member")
                    mem.set("value", str(val))
            elif "range" in param:
                r_elem = ET.SubElement(col, "range")
                for k, v in param["range"].items():
                    r_elem.set(k, str(v))

    def _build_worksheet_elem(self, ws_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        ws = ET.SubElement(parent, "worksheet")
        ws.set("name", ws_data.get("name", "Sheet"))

        # layout-options precedes table in XSD
        if "layout_options" in ws_data and isinstance(ws_data["layout_options"], dict):
            lo_elem = ET.SubElement(ws, "layout-options")
            self._dict_to_elem(ws_data["layout_options"], lo_elem)

        table = ET.SubElement(ws, "table")
        view = ET.SubElement(table, "view")

        # 1. Datasources
        if "datasources" in ws_data:
            ds_parent = ET.SubElement(view, "datasources")
            for d_data in ws_data["datasources"]:
                d_elem = ET.SubElement(ds_parent, "datasource")
                self._dict_to_elem(d_data, d_elem)

        # 2. Datasource dependencies (column instances and definitions)
        if "datasource_dependencies" in ws_data:
            for dep_data in ws_data["datasource_dependencies"]:
                dep_elem = ET.SubElement(view, "datasource-dependencies")
                self._dict_to_elem(dep_data, dep_elem)

        # 3. Filters
        for f in ws_data.get("filters", []):
            f_elem = ET.SubElement(view, "filter")
            if "attrib" in f or "children" in f or "text" in f:
                self._dict_to_elem(f, f_elem)
            else:
                if "class" in f:
                    f_elem.set("class", f["class"])
                if "column" in f:
                    f_elem.set("column", f["column"])
                if "filter-group" in f:
                    f_elem.set("filter-group", str(f["filter-group"]))
                if "included-values" in f:
                    f_elem.set("included-values", str(f["included-values"]))
                if "context" in f:
                    f_elem.set("context", str(f["context"]))
                if "min" in f:
                    m = ET.SubElement(f_elem, "min")
                    m.text = str(f["min"])
                if "max" in f:
                    m = ET.SubElement(f_elem, "max")
                    m.text = str(f["max"])
                if "function" in f or "member" in f or "level" in f:
                    gf = ET.SubElement(f_elem, "groupfilter")
                    if "function" in f:
                        gf.set("function", f["function"])
                    if "level" in f:
                        gf.set("level", f["level"])
                    if "member" in f:
                        mem = str(f["member"])
                        if not (mem.startswith('"') and mem.endswith('"')):
                            mem = f'"{mem}"'
                        gf.set("member", mem)

        # 3b. Shelf sorts
        if "shelf_sorts" in ws_data:
            ss_elem = ET.SubElement(view, "shelf-sorts")
            self._dict_to_elem(ws_data["shelf_sorts"], ss_elem)

        # 4. Slices (active filter column references)
        slices = ws_data.get("slices")
        if slices:
            slices_elem = ET.SubElement(view, "slices")
            for s_col in slices:
                c_elem = ET.SubElement(slices_elem, "column")
                c_elem.text = str(s_col)

        # 5. Aggregation (required by XSD inside view)
        agg = ET.SubElement(view, "aggregation")
        agg.set("value", "true")

        # Schema sequence: view -> style -> panes -> rows -> cols
        if "style" in ws_data and isinstance(ws_data["style"], dict):
            s_elem = ET.SubElement(table, "style")
            self._dict_to_elem(ws_data["style"], s_elem)
        else:
            ET.SubElement(table, "style")

        # Panes
        panes = ET.SubElement(table, "panes")
        if "panes" in ws_data and isinstance(ws_data["panes"], list):
            for p_dict in ws_data["panes"]:
                p_elem = ET.SubElement(panes, "pane")
                self._dict_to_elem(p_dict, p_elem)
        else:
            pane = ET.SubElement(panes, "pane")
            pane.set("id", "0")

            p_view = ET.SubElement(pane, "view")
            breakdown = ET.SubElement(p_view, "breakdown")
            breakdown.set("value", "auto")

            mark = ET.SubElement(pane, "mark")
            mark.set("class", ws_data.get("mark", "automatic"))

            # Encodings
            encodings = ws_data.get("encodings", {})
            if encodings:
                enc_elem = ET.SubElement(pane, "encodings")
                for channel, col_ref in sorted(encodings.items()):
                    ch_elem = ET.SubElement(enc_elem, channel)
                    ch_elem.set("column", str(col_ref))

        # Shelves (both rows and cols required in table by XSD)
        rows_elem = ET.SubElement(table, "rows")
        if "rows" in ws_data and ws_data["rows"]:
            rows_elem.text = str(ws_data["rows"])
        cols_elem = ET.SubElement(table, "cols")
        if "cols" in ws_data and ws_data["cols"]:
            cols_elem.text = str(ws_data["cols"])

        # Simple-id for modern Tableau 2026 XSD compliance
        norm_uuid = normalize_uuid(ws_data.get("simple_id"), ws_data.get("name", "Sheet"))
        simple_id = ET.SubElement(ws, "simple-id")
        simple_id.set("uuid", norm_uuid)

        return ws

    def _build_dashboard_elem(self, dash_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        dash = ET.SubElement(parent, "dashboard")
        dash.set("name", dash_data.get("name", "Dashboard"))

        if "style" in dash_data and isinstance(dash_data["style"], dict):
            s_elem = ET.SubElement(dash, "style")
            self._dict_to_elem(dash_data["style"], s_elem)

        if "size" in dash_data:
            size_elem = ET.SubElement(dash, "size")
            for k, v in dash_data["size"].items():
                size_elem.set(k, str(v))

        if "layout" in dash_data:
            zones_elem = ET.SubElement(dash, "zones")
            self._zone_id_counter = 1
            self._build_zone_elem(dash_data["layout"], zones_elem)

        if "devicelayouts" in dash_data and isinstance(dash_data["devicelayouts"], dict):
            dl_elem = ET.SubElement(dash, "devicelayouts")
            self._dict_to_elem(dash_data["devicelayouts"], dl_elem)

        # Simple-id for modern Tableau 2026 XSD compliance (must follow size and zones)
        norm_uuid = normalize_uuid(dash_data.get("simple_id"), dash_data.get("name", "Dashboard"))
        simple_id = ET.SubElement(dash, "simple-id")
        simple_id.set("uuid", norm_uuid)

        return dash

    def _build_zone_elem(self, zone_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        zone = ET.SubElement(parent, "zone")

        # First copy any attributes from attrib dict if present
        for k, v in zone_data.get("attrib", {}).items():
            zone.set(k, str(v))

        # Copy top-level keys as attributes if not reserved
        for k, v in zone_data.items():
            if k not in ("children", "zone_elements", "attrib", "tag", "text", "type", "name", "param"):
                if k not in zone.attrib:
                    zone.set(k, str(v))

        if "name" in zone_data:
            zone.set("name", str(zone_data["name"]))
        if "param" in zone_data:
            zone.set("param", str(zone_data["param"]))

        if "type" in zone_data:
            z_type = str(zone_data["type"])
            if "type-v2" not in zone.attrib and "type" not in zone.attrib:
                zone.set("type-v2", z_type)

        if "id" not in zone.attrib:
            zone.set("id", str(self._zone_id_counter))
            self._zone_id_counter += 1

        # 1. Child zones
        for child in zone_data.get("children", []):
            self._build_zone_elem(child, zone)

        # 2. Formatted text
        if "text" in zone_data and not any(e.get("tag") == "formatted-text" for e in zone_data.get("zone_elements", [])):
            f_text = ET.SubElement(zone, "formatted-text")
            run = ET.SubElement(f_text, "run")
            run.text = zone_data["text"]

        # 3. Trailing elements (zone-style, layout-cache)
        for elem_dict in zone_data.get("zone_elements", []):
            el = ET.SubElement(zone, elem_dict.get("tag", "item"))
            self._dict_to_elem(elem_dict, el)

        return zone

    def _extract_sheets_from_layout(self, layout: Dict[str, Any], valid_sheets: List[str]) -> List[str]:
        res = []
        s_name = layout.get("name")
        if s_name and s_name in valid_sheets and s_name not in res:
            res.append(s_name)
        for child in layout.get("children", []):
            for s in self._extract_sheets_from_layout(child, valid_sheets):
                if s not in res:
                    res.append(s)
        return res

    def _dict_to_elem(self, d: Dict[str, Any], parent: ET.Element) -> None:
        for k, v in d.get("attrib", {}).items():
            parent.set(k, str(v))
        if "text" in d:
            parent.text = d["text"]
        for child in d.get("children", []):
            c_elem = ET.SubElement(parent, child.get("tag", "item"))
            self._dict_to_elem(child, c_elem)


class DatasourceCompiler:
    """Dedicated compiler for Tableau Data Sources (.tds / .tdsx)."""

    def __init__(self, input_path: str):
        self.input_path = input_path
        self._underlying = TableauCompiler(input_path if os.path.isdir(input_path) else os.path.dirname(input_path))

    def compile(self) -> str:
        if os.path.isfile(self.input_path):
            return self._underlying._pack_standalone_datasource(self.input_path)
        return self._underlying.compile()

