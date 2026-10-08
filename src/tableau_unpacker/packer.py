"""Tableau Packer: Reassembles modular YAML specs into valid, deterministic .twb and .tds files."""

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from .yaml_codec import load_yaml
from .xml_normalizer import to_canonical_xml_string, normalize_uuid


class TableauPacker:
    """Recompiles modular YAML specifications back into Tableau .twb or .tds XML."""

    def __init__(self, input_dir: str):
        self.input_dir = input_dir
        self._zone_id_counter = 1

    def pack(self) -> str:
        """Compile directory into canonical Tableau XML string."""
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
        if os.path.exists(dash_dir):
            dash_files = [f for f in sorted(os.listdir(dash_dir)) if f.endswith(".yaml")]
            if dash_files:
                dashboards_elem = ET.SubElement(root, "dashboards")
                for f_name in dash_files:
                    with open(os.path.join(dash_dir, f_name), "r", encoding="utf-8") as f:
                        dash_data = load_yaml(f.read())
                        self._build_dashboard_elem(dash_data, dashboards_elem)
                        dashboard_names.append(dash_data.get("name", "Dashboard"))

        # 6. Windows (Canonicalized tabs)
        windows_elem = ET.SubElement(root, "windows")
        for s_name in sheet_names:
            w_elem = ET.SubElement(windows_elem, "window")
            w_elem.set("class", "worksheet")
            w_elem.set("name", s_name)
            ET.SubElement(w_elem, "viewpoints")
            ET.SubElement(w_elem, "active")
        for d_name in dashboard_names:
            w_elem = ET.SubElement(windows_elem, "window")
            w_elem.set("class", "dashboard")
            w_elem.set("name", d_name)
            ET.SubElement(w_elem, "viewpoints")
            ET.SubElement(w_elem, "active")

        return to_canonical_xml_string(root)

    def _pack_standalone_datasource(self, ds_path: str) -> str:
        with open(ds_path, "r", encoding="utf-8") as f:
            ds_data = load_yaml(f.read())

        root = ET.Element("datasource")
        root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        root.set("version", str(ds_data.get("version", "18.1")))
        if "formatted_name" in ds_data:
            root.set("formatted-name", ds_data["formatted_name"])
        root.set("inline", "true")

        self._populate_datasource(ds_data, root)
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

        self._populate_datasource(ds_data, ds_elem)
        return ds_elem

    def _populate_datasource(self, ds_data: Dict[str, Any], ds_elem: ET.Element) -> None:
        # Connection
        if "connection" in ds_data:
            conn_data = ds_data["connection"]
            conn_elem = ET.SubElement(ds_elem, "connection")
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

        # Aliases
        if ds_data.get("aliases"):
            aliases_elem = ET.SubElement(ds_elem, "aliases")
            aliases_elem.set("enabled", "yes")

        # Standard Columns
        for col in ds_data.get("columns", []):
            col_elem = ET.SubElement(ds_elem, "column")
            for attr in ["caption", "datatype", "name", "role", "type"]:
                if attr in col:
                    col_elem.set(attr, str(col[attr]))
            if "aliases" in col:
                aliases_elem = ET.SubElement(col_elem, "aliases")
                for k, v in sorted(col["aliases"].items()):
                    a_elem = ET.SubElement(aliases_elem, "alias")
                    k_str = f'"{k}"' if not (str(k).startswith('"') and str(k).endswith('"')) else str(k)
                    a_elem.set("key", k_str)
                    a_elem.set("value", v)

        # Calculations
        for calc in ds_data.get("calculations", []):
            calc_col = ET.SubElement(ds_elem, "column")
            for attr in ["caption", "datatype", "name", "role", "type"]:
                if attr in calc:
                    calc_col.set(attr, str(calc[attr]))
            calc_tag = ET.SubElement(calc_col, "calculation")
            calc_tag.set("class", "tableau")
            calc_tag.set("formula", calc.get("formula", ""))

        # Column instances under datasource
        for ci in ds_data.get("column_instances", []):
            ci_elem = ET.SubElement(ds_elem, "column-instance")
            self._dict_to_elem(ci, ci_elem)

        # Groups
        for g_data in ds_data.get("groups", []):
            g_elem = ET.SubElement(ds_elem, "group")
            self._dict_to_elem(g_data, g_elem)

        # Extract
        if "extract" in ds_data:
            ext_elem = ET.SubElement(ds_elem, "extract")
            self._dict_to_elem(ds_data["extract"], ext_elem)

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

            if "range" in param:
                r_elem = ET.SubElement(col, "range")
                for k, v in param["range"].items():
                    r_elem.set(k, str(v))

            if "allowable_values" in param:
                m_elem = ET.SubElement(col, "members")
                for val in param["allowable_values"]:
                    mem = ET.SubElement(m_elem, "member")
                    mem.set("value", str(val))

    def _build_worksheet_elem(self, ws_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        ws = ET.SubElement(parent, "worksheet")
        ws.set("name", ws_data.get("name", "Sheet"))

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
            if "class" in f:
                f_elem.set("class", f["class"])
            if "column" in f:
                f_elem.set("column", f["column"])
            if "function" in f or "member" in f:
                gf = ET.SubElement(f_elem, "groupfilter")
                if "function" in f:
                    gf.set("function", f["function"])
                if "member" in f:
                    mem = str(f["member"])
                    if not (mem.startswith('"') and mem.endswith('"')):
                        mem = f'"{mem}"'
                    gf.set("member", mem)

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
        ET.SubElement(table, "style")

        # Panes & Mark (view/breakdown precedes mark in XSD)
        panes = ET.SubElement(table, "panes")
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

        if "size" in dash_data:
            size_elem = ET.SubElement(dash, "size")
            for k, v in dash_data["size"].items():
                size_elem.set(k, str(v))

        if "layout" in dash_data:
            zones_elem = ET.SubElement(dash, "zones")
            self._zone_id_counter = 1
            self._build_zone_elem(dash_data["layout"], zones_elem)

        # Simple-id for modern Tableau 2026 XSD compliance (must follow size and zones)
        norm_uuid = normalize_uuid(dash_data.get("simple_id"), dash_data.get("name", "Dashboard"))
        simple_id = ET.SubElement(dash, "simple-id")
        simple_id.set("uuid", norm_uuid)

        return dash

    def _build_zone_elem(self, zone_data: Dict[str, Any], parent: ET.Element) -> ET.Element:
        zone = ET.SubElement(parent, "zone")
        zone.set("id", str(self._zone_id_counter))
        self._zone_id_counter += 1

        # Coordinates x, y, w, h required by XSD
        zone.set("h", str(zone_data.get("h", "100000")))
        zone.set("w", str(zone_data.get("w", "100000")))
        zone.set("x", str(zone_data.get("x", "0")))
        zone.set("y", str(zone_data.get("y", "0")))

        z_type = zone_data.get("type", "container")
        zone.set("type-v2", z_type)

        if "name" in zone_data:
            zone.set("name", zone_data["name"])
        if "param" in zone_data:
            zone.set("param", zone_data["param"])

        if "text" in zone_data:
            f_text = ET.SubElement(zone, "formatted-text")
            run = ET.SubElement(f_text, "run")
            run.text = zone_data["text"]

        for child in zone_data.get("children", []):
            self._build_zone_elem(child, zone)

        return zone

    def _dict_to_elem(self, d: Dict[str, Any], parent: ET.Element) -> None:
        for k, v in d.get("attrib", {}).items():
            parent.set(k, str(v))
        if "text" in d:
            parent.text = d["text"]
        for child in d.get("children", []):
            c_elem = ET.SubElement(parent, child.get("tag", "item"))
            self._dict_to_elem(child, c_elem)

    reconstruct = pack


TableauReconstructor = TableauPacker
