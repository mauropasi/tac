"""Tableau Unpacker: Deconstructs .twb and .tds files into modular YAML specs."""

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from .yaml_codec import dump_yaml
from .xml_normalizer import strip_thumbnails, normalize_windows, normalize_uuid


def slugify(value: str) -> str:
    """Convert string to filesystem-safe identifier."""
    cleaned = re.sub(r"[^\w\s-]", "", value).strip().lower()
    return re.sub(r"[-\s]+", "_", cleaned) or "unnamed"


class TableauUnpacker:
    """Unpacks Tableau Workbooks (.twb) and Data Sources (.tds) into human-readable YAML specs."""

    def __init__(self, xml_content: str, assets: Optional[Dict[str, bytes]] = None):
        self.xml_content = xml_content
        self.root = ET.fromstring(xml_content)
        self.assets = assets or {}

    @classmethod
    def from_file(cls, filepath: str) -> "TableauUnpacker":
        if zipfile.is_zipfile(filepath):
            assets = {}
            primary_xml = None
            with zipfile.ZipFile(filepath, "r") as zf:
                for name in zf.namelist():
                    data = zf.read(name)
                    if (name.endswith(".twb") or name.endswith(".tds")) and "/" not in name:
                        primary_xml = data.decode("utf-8")
                    else:
                        assets[name] = data
            if not primary_xml:
                # Look in root
                for name in zf.namelist():
                    if name.endswith(".twb") or name.endswith(".tds"):
                        primary_xml = zf.read(name).decode("utf-8")
                        break
            if not primary_xml:
                raise ValueError(f"No .twb or .tds found in packaged archive '{filepath}'.")
            return cls(primary_xml, assets=assets)
        else:
            with open(filepath, "r", encoding="utf-8") as f:
                return cls(f.read())

    def unpack(self, output_dir: str) -> Dict[str, Any]:
        """Deconstruct document into output directory and return manifest of created artifacts."""
        os.makedirs(output_dir, exist_ok=True)
        strip_thumbnails(self.root)
        normalize_windows(self.root)

        # Write assets if present
        if self.assets:
            assets_dir = os.path.join(output_dir, "assets")
            for rel_path, data in self.assets.items():
                target_asset = os.path.join(assets_dir, rel_path)
                os.makedirs(os.path.dirname(target_asset), exist_ok=True)
                with open(target_asset, "wb") as f:
                    f.write(data)

        tag = self.root.tag.lower()
        if tag == "workbook":
            return self._unpack_workbook(output_dir)
        elif tag == "datasource":
            return self._unpack_standalone_datasource(output_dir)
        else:
            raise ValueError(f"Unsupported Tableau XML root tag: <{self.root.tag}>")

    def _unpack_workbook(self, output_dir: str) -> Dict[str, Any]:
        created_files = []

        # 1. Workbook Core Metadata
        wb_meta = {
            "type": "tableau_workbook",
            "version": self.root.get("version", "18.1"),
            "original_version": self.root.get("original-version"),
            "source_build": self.root.get("source-build") or "2026.2.0 (20262.26.0101.0000)",
            "source_platform": self.root.get("source-platform", "mac"),
            "xml_base": self.root.get("xml:base"),
        }
        # Filter None values
        wb_meta = {k: v for k, v in wb_meta.items() if v is not None}

        # Change manifest tags
        manifest_elem = self.root.find("document-format-change-manifest")
        if manifest_elem is not None:
            wb_meta["change_manifest"] = [child.tag for child in list(manifest_elem)]

        # Style-theme
        st_elem = self.root.find("style-theme")
        if st_elem is not None:
            wb_meta["style_theme"] = st_elem.get("name", "clean")

        # Preferences
        pref_elem = self.root.find("preferences")
        if pref_elem is not None:
            wb_meta["preferences"] = self._elem_to_dict(pref_elem)

        # Actions
        actions_elem = self.root.find("actions")
        if actions_elem is not None:
            wb_meta["actions"] = self._elem_to_dict(actions_elem)

        meta_path = os.path.join(output_dir, "workbook.yaml")
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(wb_meta) + "\n")
        created_files.append(meta_path)

        # 2. Datasources & Parameters
        ds_dir = os.path.join(output_dir, "datasources")
        os.makedirs(ds_dir, exist_ok=True)

        datasources_elem = self.root.find("datasources")
        if datasources_elem is not None:
            for ds in datasources_elem.findall("datasource"):
                ds_name = ds.get("name", "")
                ds_role = ds.get("role", "")
                formatted_name = ds.get("formatted-name") or ds.get("caption") or ds_name

                if ds_name == "Parameters" or ds_role == "parameter":
                    # Parameters spec
                    params_data = self._parse_parameters_datasource(ds)
                    param_path = os.path.join(ds_dir, "parameters.yaml")
                    with open(param_path, "w", encoding="utf-8") as f:
                        f.write(dump_yaml(params_data) + "\n")
                    created_files.append(param_path)
                else:
                    # Regular datasource spec
                    ds_data = self._parse_datasource(ds)
                    slug = slugify(formatted_name) or "datasource"
                    ds_path = os.path.join(ds_dir, f"{slug}.yaml")
                    with open(ds_path, "w", encoding="utf-8") as f:
                        f.write(dump_yaml(ds_data) + "\n")
                    created_files.append(ds_path)

        # 3. Worksheets
        ws_dir = os.path.join(output_dir, "worksheets")
        os.makedirs(ws_dir, exist_ok=True)
        worksheets_elem = self.root.find("worksheets")
        if worksheets_elem is not None:
            for ws in worksheets_elem.findall("worksheet"):
                ws_name = ws.get("name", "Untitled")
                ws_data = self._parse_worksheet(ws)
                slug = slugify(ws_name)
                ws_path = os.path.join(ws_dir, f"{slug}.yaml")
                with open(ws_path, "w", encoding="utf-8") as f:
                    f.write(dump_yaml(ws_data) + "\n")
                created_files.append(ws_path)

        # 4. Dashboards
        dash_dir = os.path.join(output_dir, "dashboards")
        dashboards_elem = self.root.find("dashboards")
        if dashboards_elem is not None and len(dashboards_elem.findall("dashboard")) > 0:
            os.makedirs(dash_dir, exist_ok=True)
            for dash in dashboards_elem.findall("dashboard"):
                dash_name = dash.get("name", "Dashboard")
                dash_data = self._parse_dashboard(dash)
                slug = slugify(dash_name)
                dash_path = os.path.join(dash_dir, f"{slug}.yaml")
                with open(dash_path, "w", encoding="utf-8") as f:
                    f.write(dump_yaml(dash_data) + "\n")
                created_files.append(dash_path)

        return {"type": "workbook", "files": created_files}

    def _unpack_standalone_datasource(self, output_dir: str) -> Dict[str, Any]:
        """Unpack standalone .tds file."""
        ds_data = self._parse_datasource(self.root)
        ds_data["type"] = "tableau_datasource"
        ds_data["version"] = self.root.get("version", "18.1")
        ds_data["formatted_name"] = self.root.get("formatted-name")

        ds_path = os.path.join(output_dir, "datasource.yaml")
        with open(ds_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(ds_data) + "\n")

        return {"type": "datasource", "files": [ds_path]}

    def _parse_datasource(self, elem: ET.Element) -> Dict[str, Any]:
        """Deconstruct a <datasource> into clean connection, metadata, columns, and calculations."""
        data: Dict[str, Any] = {
            "name": elem.get("name"),
            "caption": elem.get("caption") or elem.get("formatted-name"),
            "inline": elem.get("inline") == "true",
        }

        # Connection info
        conn_elem = elem.find("connection")
        if conn_elem is not None:
            data["connection"] = self._parse_connection(conn_elem)

        # Columns and Calculations separation
        columns = []
        calculations = []
        for col in elem.findall("column"):
            col_dict = {
                "name": col.get("name"),
                "caption": col.get("caption"),
                "datatype": col.get("datatype"),
                "role": col.get("role"),
                "type": col.get("type"),
            }
            # Remove None values
            col_dict = {k: v for k, v in col_dict.items() if v is not None}

            calc_elem = col.find("calculation")
            if calc_elem is not None:
                col_dict["formula"] = calc_elem.get("formula", "").strip()
                calculations.append(col_dict)
            else:
                # Check for aliases
                aliases = {}
                alias_parent = col.find("aliases")
                if alias_parent is not None:
                    for a in alias_parent.findall("alias"):
                        k = a.get("key", "")
                        if k and k.startswith('"') and k.endswith('"'):
                            k = k[1:-1]
                        aliases[k] = a.get("value")
                if aliases:
                    col_dict["aliases"] = aliases
                columns.append(col_dict)

        if columns:
            data["columns"] = columns
        if calculations:
            data["calculations"] = calculations

        # Aliases
        if elem.find("aliases") is not None:
            data["aliases"] = True

        if elem.get("version"):
            data["version"] = elem.get("version")

        # Column instances directly under datasource
        col_instances = [self._elem_to_dict(ci) for ci in elem.findall("column-instance")]
        if col_instances:
            data["column_instances"] = col_instances

        # Groups
        groups = [self._elem_to_dict(g) for g in elem.findall("group")]
        if groups:
            data["groups"] = groups

        # Extract
        ext_elem = elem.find("extract")
        if ext_elem is not None:
            data["extract"] = self._elem_to_dict(ext_elem)

        return {k: v for k, v in data.items() if v is not None}

    def _parse_connection(self, conn: ET.Element) -> Dict[str, Any]:
        conn_data: Dict[str, Any] = {
            "class": conn.get("class"),
            "dbname": conn.get("dbname"),
            "server": conn.get("server"),
            "username": conn.get("username"),
            "authentication": conn.get("authentication"),
        }
        conn_data = {k: v for k, v in conn_data.items() if v is not None}

        # Named connections
        named_conns = []
        named_parent = conn.find("named-connections")
        if named_parent is not None:
            for nc in named_parent.findall("named-connection"):
                nc_entry = {"name": nc.get("name")}
                if nc.get("caption") is not None:
                    nc_entry["caption"] = nc.get("caption")
                inner_conn = nc.find("connection")
                if inner_conn is not None:
                    nc_entry["connection"] = {k: v for k, v in inner_conn.attrib.items()}
                named_conns.append(nc_entry)
        if named_conns:
            conn_data["named_connections"] = named_conns

        # Relation (table or custom SQL)
        relation = conn.find("relation")
        if relation is not None:
            rel_dict = {k: v for k, v in relation.attrib.items()}
            if relation.text and relation.text.strip():
                rel_dict["query"] = relation.text.strip()
            conn_data["relation"] = rel_dict

        # Column mappings
        cols_elem = conn.find("cols")
        if cols_elem is not None:
            col_maps = {}
            for m in cols_elem.findall("map"):
                col_maps[m.get("key")] = m.get("value")
            if col_maps:
                conn_data["cols_map"] = col_maps

        # Metadata records (offline schema of connection)
        mr_elem = conn.find("metadata-records")
        if mr_elem is not None:
            conn_data["metadata_records"] = self._elem_to_dict(mr_elem)

        return conn_data

    def _parse_parameters_datasource(self, ds: ET.Element) -> Dict[str, Any]:
        params = []
        for col in ds.findall("column"):
            p_data = {
                "name": col.get("name"),
                "caption": col.get("caption"),
                "datatype": col.get("datatype"),
                "role": col.get("role", "measure"),
                "type": col.get("type", "quantitative"),
                "value": col.get("value"),
                "param_domain_type": col.get("param-domain-type"),
            }
            range_elem = col.find("range")
            if range_elem is not None:
                p_data["range"] = {k: v for k, v in range_elem.attrib.items()}
            
            members = []
            members_elem = col.find("members")
            if members_elem is not None:
                for m in members_elem.findall("member"):
                    members.append(m.get("value"))
            if members:
                p_data["allowable_values"] = members

            params.append({k: v for k, v in p_data.items() if v is not None})

        return {"parameters": params}

    def _parse_worksheet(self, ws: ET.Element) -> Dict[str, Any]:
        data: Dict[str, Any] = {"name": ws.get("name")}
        table = ws.find("table")
        if table is None:
            return data

        # Rows and Cols shelves
        rows_elem = table.find("rows")
        if rows_elem is not None and rows_elem.text:
            data["rows"] = rows_elem.text.strip()

        cols_elem = table.find("cols")
        if cols_elem is not None and cols_elem.text:
            data["cols"] = cols_elem.text.strip()

        # View dependencies & filters
        view = table.find("view")
        if view is not None:
            # Datasources referenced by the view
            datasources = [self._elem_to_dict(d) for d in view.findall("datasources/datasource")]
            if datasources:
                data["datasources"] = datasources

            # Datasource dependencies (column instances and field bindings)
            deps = [self._elem_to_dict(dep) for dep in view.findall("datasource-dependencies")]
            if deps:
                data["datasource_dependencies"] = deps

            # Filters
            filters = []
            for f in view.findall("filter"):
                f_data = {
                    "column": f.get("column"),
                    "class": f.get("class"),
                }
                groupfilter = f.find("groupfilter")
                if groupfilter is not None:
                    f_data["function"] = groupfilter.get("function")
                    mem = groupfilter.get("member")
                    if mem and mem.startswith('"') and mem.endswith('"'):
                        mem = mem[1:-1]
                    f_data["member"] = mem
                filters.append({k: v for k, v in f_data.items() if v is not None})
            if filters:
                data["filters"] = filters

            # Slices (active filter column references)
            slices_elem = view.find("slices")
            if slices_elem is not None:
                slices = [c.text.strip() for c in slices_elem.findall("column") if c.text and c.text.strip()]
                if slices:
                    data["slices"] = slices

        # Panes & Mark type & Encodings
        panes = table.find("panes")
        if panes is not None:
            pane = panes.find("pane")
            if pane is not None:
                mark = pane.find("mark")
                if mark is not None:
                    data["mark"] = mark.get("class", "automatic")

                encodings = {}
                enc_parent = pane.find("encodings")
                if enc_parent is not None:
                    for enc in list(enc_parent):
                        channel = enc.tag
                        encodings[channel] = enc.get("column")
                if encodings:
                    data["encodings"] = encodings

        simple_id = ws.find("simple-id")
        data["simple_id"] = normalize_uuid(simple_id.get("uuid") if simple_id is not None else None, ws.get("name", "Sheet"))

        return data

    def _parse_dashboard(self, dash: ET.Element) -> Dict[str, Any]:
        data: Dict[str, Any] = {"name": dash.get("name")}

        simple_id = dash.find("simple-id")
        data["simple_id"] = normalize_uuid(simple_id.get("uuid") if simple_id is not None else None, dash.get("name", "Dashboard"))

        size = dash.find("size")
        if size is not None:
            data["size"] = {k: v for k, v in size.attrib.items()}

        zones = dash.find("zones")
        if zones is not None:
            root_zone = zones.find("zone")
            if root_zone is not None:
                data["layout"] = self._parse_zone(root_zone)

        return data

    def _parse_zone(self, zone: ET.Element) -> Dict[str, Any]:
        z_dict: Dict[str, Any] = {
            "type": zone.get("type-v2") or zone.get("type", "container"),
            "h": zone.get("h", "100000"),
            "w": zone.get("w", "100000"),
            "x": zone.get("x", "0"),
            "y": zone.get("y", "0"),
        }
        if zone.get("name"):
            z_dict["name"] = zone.get("name")
        if zone.get("param"):
            z_dict["param"] = zone.get("param")

        # Formatted text if present
        text_elem = zone.find("formatted-text")
        if text_elem is not None:
            runs = [r.text for r in text_elem.findall("run") if r.text]
            if runs:
                z_dict["text"] = "".join(runs).strip()

        children = [self._parse_zone(child) for child in zone.findall("zone")]
        if children:
            z_dict["children"] = children

        return z_dict

    def _elem_to_dict(self, elem: ET.Element) -> Dict[str, Any]:
        res: Dict[str, Any] = {"tag": elem.tag, "attrib": dict(elem.attrib)}
        children = [self._elem_to_dict(c) for c in list(elem)]
        if children:
            res["children"] = children
        if elem.text and elem.text.strip():
            res["text"] = elem.text.strip()
        return res

    deconstruct = unpack


TableauDeconstructor = TableauUnpacker
