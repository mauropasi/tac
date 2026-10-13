"""Tableau Decompiler: Decompiles .twb and .tds files into modular YAML specs."""

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from .yaml_codec import dump_yaml
from .xml_normalizer import strip_thumbnails, normalize_windows, normalize_uuid
from .compiler import resolve_formula_references


def slugify(value: str) -> str:
    """Convert string to filesystem-safe identifier."""
    cleaned = re.sub(r"[^\w\s-]", "", value).strip().lower()
    return re.sub(r"[-\s]+", "_", cleaned) or "unnamed"


def calc_slugify(value: str) -> str:
    """Convert calculation caption/name to a clean, unique snake_case slug."""
    t = value.replace("+", "_plus").replace("-", "_minus").replace("%", "_pct").replace(".", "_")
    cleaned = re.sub(r"[^\w\s]", "", t).strip().lower()
    return re.sub(r"[\s_]+", "_", cleaned).strip("_") or "calc"


class TableauDecompiler:
    """Decompiles Tableau Workbooks (.twb) and Data Sources (.tds) into human-readable YAML specs."""

    def __init__(
        self,
        xml_content: str,
        assets: Optional[Dict[str, bytes]] = None,
        preserve_ids: bool = False,
    ):
        self.xml_content = xml_content
        self.root = ET.fromstring(xml_content)
        self.assets = assets or {}
        self.preserve_ids = preserve_ids

    @classmethod
    def from_file(cls, filepath: str, preserve_ids: bool = False) -> "TableauDecompiler":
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
            return cls(primary_xml, assets=assets, preserve_ids=preserve_ids)
        else:
            with open(filepath, "r", encoding="utf-8") as f:
                return cls(f.read(), preserve_ids=preserve_ids)

    def decompile(self, output_dir: str) -> Dict[str, Any]:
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

        # External (shapes and images)
        ext_elem = self.root.find("external")
        if ext_elem is not None:
            wb_meta["external"] = self._elem_to_dict(ext_elem)

        # Windows (viewpoints, cards, tabs)
        windows_elem = self.root.find("windows")
        if windows_elem is not None:
            windows = [self._elem_to_dict(w) for w in windows_elem.findall("window")]
            if windows:
                wb_meta["windows"] = windows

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

    def _unpack_standalone_datasource(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
        """Unpack standalone .tds file into clean human-authored DSL spec (or legacy AST)."""
        if format == "dsl":
            ds_data = self._parse_datasource_dsl(self.root)
        else:
            ds_data = self._parse_datasource(self.root)
            ds_data["type"] = "tableau_datasource"
            ds_data["version"] = self.root.get("version", "18.1")
            ds_data["formatted_name"] = self.root.get("formatted-name")

        ds_path = os.path.join(output_dir, "datasource.yaml")
        with open(ds_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(ds_data) + "\n")

        return {"type": "datasource", "files": [ds_path]}

    def _parse_datasource_dsl(self, elem: ET.Element) -> Dict[str, Any]:
        """Deconstruct a <datasource> into clean DSL schema v1 explicit specification."""
        ds_name = slugify(elem.get("formatted-name") or elem.get("caption") or elem.get("name") or "datasource")
        ds_label = elem.get("formatted-name") or elem.get("caption")
        data = {
            "name": ds_name,
            "version": elem.get("version", "1.0"),
        }
        if ds_label:
            data["label"] = ds_label

        # 1. Folders
        field_folder_map = {}
        folders = []
        for f in elem.findall("folder"):
            f_name = f.get("name")
            if f_name:
                folders.append(f_name)
                for fi in f.findall("folder-item"):
                    item_name = fi.get("name")
                    if item_name:
                        field_folder_map[item_name] = f_name
        if folders:
            data["folders"] = folders

        # Date options
        date_opts_elem = elem.find("date-options")
        if date_opts_elem is not None and date_opts_elem.attrib:
            data["date_options"] = {k.replace("-", "_"): v for k, v in date_opts_elem.attrib.items()}

        # 2. Connection & Model
        conn_elem = elem.find("connection")
        cols_mapping = {}
        if conn_elem is not None:
            nc_elem = conn_elem.find("named-connections/named-connection")
            if nc_elem is not None:
                inner = nc_elem.find("connection")
                if inner is not None:
                    c_type = inner.get("class", "generic")
                    c_dict = {
                        "type": c_type,
                        "server": inner.get("server") or conn_elem.get("server"),
                        "database": inner.get("dbname") or conn_elem.get("dbname"),
                        "schema": inner.get("schema"),
                        "warehouse": inner.get("warehouse"),
                        "username": conn_elem.get("username"),
                    }
                    data["connection"] = {k: v for k, v in c_dict.items() if v is not None}
            else:
                c_type = conn_elem.get("class", "generic")
                c_dict = {
                    "type": c_type,
                    "server": conn_elem.get("server"),
                    "database": conn_elem.get("dbname"),
                    "username": conn_elem.get("username"),
                }
                data["connection"] = {k: v for k, v in c_dict.items() if v is not None}

            cols_map_elem = conn_elem.find("cols")
            if cols_map_elem is not None:
                for m in cols_map_elem.findall("map"):
                    cols_mapping[m.get("key")] = m.get("value")

        # 3. Model topology (Tableau 2020.2+ object-graph or legacy single table/collection/join)
        model_tables: Dict[str, Any] = {}
        og_elem = elem.find("object-graph")
        if og_elem is not None:
            objects_elem = og_elem.find("objects")
            if objects_elem is not None:
                for obj in objects_elem.findall("object"):
                    obj_id = obj.get("id")
                    obj_caption = obj.get("caption")
                    props = obj.find("properties")
                    rel = props.find("relation") if props is not None else None
                    if rel is not None:
                        ps = self._parse_physical_relation(rel)
                    else:
                        ps = {"type": "table", "table_name": obj_id}
                    model_tables[obj_id] = {
                        "label": obj_caption or obj_id,
                        "physical_structure": ps,
                    }
            relationships = []
            rels_elem = og_elem.find("relationships")
            if rels_elem is not None:
                for r in rels_elem.findall("relationship"):
                    first_ep = r.find("first-end-point")
                    second_ep = r.find("second-end-point")
                    left_tbl = first_ep.get("object-id", "") if first_ep is not None else ""
                    right_tbl = second_ep.get("object-id", "") if second_ep is not None else ""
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
                    rel_dict = {
                        "left_table": left_tbl,
                        "right_table": right_tbl,
                        "operator": operator,
                        "on_left": on_left,
                        "on_right": on_right,
                    }
                    if second_ep is not None and (second_ep.get("unique-key") == "true" or second_ep.get("is-db-set-unique-key") == "true"):
                        rel_dict["cardinality"] = "many_to_one"
                    relationships.append(rel_dict)
            if model_tables:
                data["model"] = {
                    "tables": model_tables,
                }
                if relationships:
                    data["model"]["relationships"] = relationships
        elif conn_elem is not None:
            rel_elem = conn_elem.find("relation")
            if rel_elem is not None:
                if rel_elem.get("type") == "collection":
                    model_tables = {}
                    for child_rel in rel_elem.findall("relation"):
                        c_name = child_rel.get("name", "table")
                        ps = self._parse_physical_relation(child_rel)
                        model_tables[c_name] = {
                            "label": c_name,
                            "physical_structure": ps,
                        }
                    data["model"] = {"tables": model_tables}
                else:
                    rel_name = rel_elem.get("name", "main_table")
                    ps = self._parse_physical_relation(rel_elem)
                    data["model"] = {
                        "tables": {
                            rel_name: {
                                "label": rel_name,
                                "physical_structure": ps,
                            }
                        }
                    }

        # 3. Columns & Calculations
        columns = {}
        calculations = {}

        for col in elem.findall("column"):
            raw_name = col.get("name", "")
            datatype = col.get("datatype", "")
            if datatype == "table" or "__tableau_internal_object_id__" in raw_name:
                continue

            caption = col.get("caption")
            calc_elem = col.find("calculation")

            if calc_elem is not None:
                formula = calc_elem.get("formula", "").strip()
                if self.preserve_ids:
                    slug = calc_slugify(caption or raw_name.strip("[]"))
                    calc_id = raw_name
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
                while slug in calculations:
                    slug = f"{base_slug}_{cnt}"
                    cnt += 1

                c_dict = {
                    "formula": formula,
                    "role": col.get("role", "measure"),
                    "data_type": col.get("datatype", "real"),
                    "type": col.get("type", "quantitative"),
                }
                calc_cls = calc_elem.get("class", "tableau")
                if calc_cls != "tableau":
                    c_dict["class"] = calc_cls
                    if calc_elem.get("column"):
                        c_dict["column"] = calc_elem.get("column", "").strip("[]")
                if caption:
                    c_dict["label"] = caption
                if calc_id:
                    c_dict["id"] = calc_id
                if raw_name in field_folder_map:
                    c_dict["folder"] = field_folder_map[raw_name]
                if col.get("hidden") == "true":
                    c_dict["hidden"] = True
                if col.get("aggregation"):
                    c_dict["aggregation"] = col.get("aggregation").lower()
                if col.get("default-format"):
                    c_dict["format"] = col.get("default-format")

                calculations[slug] = {k: v for k, v in c_dict.items() if v is not None}
            else:
                inner = raw_name.strip("[]")
                slug = calc_slugify(caption or inner)

                base_slug = slug
                cnt = 2
                while slug in columns:
                    slug = f"{base_slug}_{cnt}"
                    cnt += 1

                c_dict = {
                    "data_type": col.get("datatype", "string"),
                    "role": col.get("role", "dimension"),
                    "type": col.get("type", "nominal"),
                }
                if caption:
                    c_dict["label"] = caption

                mapped_val = cols_mapping.get(raw_name)
                if mapped_val:
                    parts = [p.strip("[]") for p in mapped_val.split(".")]
                    if len(parts) >= 2:
                        tbl_part, remote_col = parts[0], parts[1]
                        if tbl_part and (not model_tables or tbl_part != list(model_tables.keys())[0]):
                            c_dict["table"] = tbl_part
                        if remote_col != slug:
                            c_dict["remote_name"] = remote_col
                    else:
                        remote_col = parts[0]
                        if remote_col != slug:
                            c_dict["remote_name"] = remote_col
                elif inner != slug:
                    c_dict["remote_name"] = inner

                if raw_name in field_folder_map:
                    c_dict["folder"] = field_folder_map[raw_name]
                if col.get("hidden") == "true":
                    c_dict["hidden"] = True
                if col.get("aggregation"):
                    c_dict["aggregation"] = col.get("aggregation").lower()
                if col.get("default-format"):
                    c_dict["format"] = col.get("default-format")
                if col.get("semantic-role"):
                    c_dict["geographic_role"] = col.get("semantic-role")

                alias_parent = col.find("aliases")
                if alias_parent is not None:
                    aliases = {}
                    for a in alias_parent.findall("alias"):
                        k = a.get("key", "").strip('"')
                        aliases[k] = a.get("value")
                    if aliases:
                        c_dict["aliases"] = aliases

                columns[slug] = {k: v for k, v in c_dict.items() if v is not None}

        # Build field mapping for rewriting formula calculation references
        raw_to_slug = {}
        for slug, c_info in columns.items():
            raw_to_slug[slug] = slug
            if "remote_name" in c_info:
                raw_to_slug[c_info["remote_name"]] = slug
        for slug, calc_info in calculations.items():
            raw_to_slug[slug] = slug
            if "id" in calc_info:
                clean_id = calc_info["id"].strip("[]")
                raw_to_slug[clean_id] = slug
            if "label" in calc_info:
                raw_to_slug[calc_info["label"]] = slug

        # Rewrite formulas using human-readable field slugs
        for slug, calc_info in calculations.items():
            if "formula" in calc_info:
                calc_info["formula"] = resolve_formula_references(calc_info["formula"], raw_to_slug)

        if columns:
            data["columns"] = columns
        if calculations:
            data["calculations"] = calculations

        # 4. Sets and Groups
        groups = {}
        sets = {}
        for g in elem.findall("group"):
            g_name = g.get("name", "").strip("[]")
            g_caption = g.get("caption")
            slug = calc_slugify(g_caption or g_name)
            if g.get("{http://www.tableausoftware.com/xml/user}ui-builder") == "filter-group" or g.get("user:ui-builder") == "filter-group":
                target_field = g.get("field", "").strip("[]")
                members = [m.get("value") for m in g.findall("member") if m.get("value") is not None]
                s_dict = {
                    "field": raw_to_slug.get(target_field, target_field),
                    "members": members,
                }
                if g_caption:
                    s_dict["label"] = g_caption
                sets[slug] = s_dict
            else:
                grp_items = {}
                for gi in g.findall("group-item"):
                    gi_name = gi.get("name", "")
                    members = [m.get("value") for m in gi.findall("member") if m.get("value") is not None]
                    grp_items[gi_name] = members
                if grp_items:
                    g_dict = {"groups": grp_items}
                    if g_caption:
                        g_dict["label"] = g_caption
                    target_field = g.get("field", "").strip("[]")
                    if target_field:
                        g_dict["field"] = raw_to_slug.get(target_field, target_field)
                    groups[slug] = g_dict
        if sets:
            data["sets"] = sets
        if groups:
            data["groups"] = groups

        # 5. Filters
        filters = {}
        for flt in elem.findall("filter"):
            col_target = flt.get("column", "").strip("[]")
            if not col_target:
                continue
            flt_slug = calc_slugify(col_target)
            flt_dict = {"field": raw_to_slug.get(col_target, col_target)}
            if flt.get("formula"):
                flt_dict["formula"] = resolve_formula_references(flt.get("formula"), raw_to_slug)

            # Detect exclude / exclusive enumeration
            root_gf = flt.find("groupfilter")
            if root_gf is not None and (
                root_gf.get("function") == "except"
                or root_gf.get("{http://www.tableausoftware.com/xml/user}ui-enumeration") == "exclusive"
                or root_gf.get("user:ui-enumeration") == "exclusive"
            ):
                flt_dict["behavior"] = "exclude"

            gf_members = []
            for gf in flt.findall(".//groupfilter"):
                m = gf.get("member")
                if m is not None:
                    # Strip surrounding double quotes if present
                    if m.startswith('"') and m.endswith('"') and len(m) >= 2:
                        m = m[1:-1]
                    gf_members.append(m)
            if gf_members:
                flt_dict["values"] = gf_members
            filters[flt_slug] = flt_dict
        if filters:
            data["filters"] = filters

        # 6. Hierarchies
        drill_paths = elem.find("drill-paths")
        if drill_paths is not None:
            hierarchies = {}
            for dp in drill_paths.findall("drill-path"):
                h_name = dp.get("name", "Hierarchy")
                h_slug = slugify(h_name)
                h_fields = []
                for f in dp.findall("field"):
                    if f.text and f.text.strip():
                        raw_f = f.text.strip("[]")
                        h_fields.append(raw_to_slug.get(raw_f, slugify(raw_f)))
                hierarchies[h_slug] = {"label": h_name, "fields": h_fields}
            if hierarchies:
                data["hierarchies"] = hierarchies

        return data

    def _parse_physical_relation(self, rel_elem: ET.Element) -> Dict[str, Any]:
        """Parse physical relation into table, custom SQL, or join specification."""
        rel_type = rel_elem.get("type", "table")
        if rel_type == "join":
            join_type = rel_elem.get("join", "inner")
            clause = rel_elem.find("clause")
            operator = "="
            on_left = ""
            on_right = ""
            if clause is not None:
                expr = clause.find("expression")
                if expr is not None:
                    operator = expr.get("op", "=")
                    sub_exprs = expr.findall("expression")
                    if len(sub_exprs) >= 2:
                        on_left = sub_exprs[0].get("op", "")
                        on_right = sub_exprs[1].get("op", "")
            child_rels = [c for c in list(rel_elem) if c.tag == "relation"]
            left_struct = self._parse_physical_relation(child_rels[0]) if len(child_rels) > 0 else {}
            right_struct = self._parse_physical_relation(child_rels[1]) if len(child_rels) > 1 else {}
            return {
                "type": "join",
                "join_type": join_type,
                "operator": operator,
                "on_left": on_left,
                "on_right": on_right,
                "left": left_struct,
                "right": right_struct,
            }
        elif rel_type in ("text", "custom_sql"):
            return {
                "type": "custom_sql",
                "query": rel_elem.text.strip() if rel_elem.text else "",
            }
        else:
            tbl_raw = rel_elem.get("table", "")
            parts = [p.strip("[]") for p in tbl_raw.split(".") if p]
            tbl_name = parts[-1] if parts else rel_elem.get("name", "")
            schema_name = parts[-2] if len(parts) >= 2 else rel_elem.get("schema")
            res: Dict[str, Any] = {
                "type": "table",
                "table_name": tbl_name,
            }
            if schema_name:
                res["schema"] = schema_name
            return res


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
        calculations = {}
        for col in elem.findall("column"):
            col_name = col.get("name", "")
            col_dt = col.get("datatype", "")
            if col_dt == "table" or "__tableau_internal_object_id__" in col_name:
                continue

            calc_elem = col.find("calculation")
            if calc_elem is not None:
                name = col.get("name", "")
                caption = col.get("caption")
                formula = calc_elem.get("formula", "").strip()

                calc_dict = {
                    "datatype": col.get("datatype"),
                    "role": col.get("role"),
                    "type": col.get("type"),
                }
                calc_cls = calc_elem.get("class", "tableau")
                if calc_cls != "tableau":
                    calc_dict["class"] = calc_cls
                    if calc_elem.get("column"):
                        calc_dict["column"] = calc_elem.get("column", "").strip("[]")
                if caption:
                    calc_dict["name"] = caption
                if col.get("hidden") == "true":
                    calc_dict["hidden"] = True
                if col.get("aggregation"):
                    calc_dict["aggregation"] = col.get("aggregation")
                if col.get("datatype-customized") == "true":
                    calc_dict["datatype_customized"] = True
                if col.get("default-format"):
                    calc_dict["default_format"] = col.get("default-format")
                calc_dict["formula"] = formula

                # Determine slug and whether explicit 'id' is required
                if self.preserve_ids:
                    slug = calc_slugify(caption or name.strip("[]"))
                    calc_dict["id"] = name
                elif name == "[Number of Records]":
                    slug = "number_of_records"
                    calc_dict["id"] = "[Number of Records]"
                elif name.startswith("[Calculation_"):
                    inner = name[1:-1]
                    suffix = inner[len("Calculation_"):]
                    if not suffix.isdigit() and re.match(r"^[a-zA-Z0-9_]+$", suffix):
                        slug = suffix
                    else:
                        slug = calc_slugify(caption or inner)
                        calc_dict["id"] = name
                else:
                    slug = calc_slugify(caption or name.strip("[]"))
                    calc_dict["id"] = name

                # Ensure slug uniqueness within this datasource
                base_slug = slug
                cnt = 2
                while slug in calculations:
                    slug = f"{base_slug}_{cnt}"
                    cnt += 1

                calc_dict = {k: v for k, v in calc_dict.items() if v is not None}
                calculations[slug] = calc_dict
            else:
                col_dict = {
                    "name": col.get("name"),
                    "caption": col.get("caption"),
                    "datatype": col.get("datatype"),
                    "role": col.get("role"),
                    "type": col.get("type"),
                }
                if col.get("hidden") == "true":
                    col_dict["hidden"] = True
                if col.get("aggregation"):
                    col_dict["aggregation"] = col.get("aggregation")
                if col.get("datatype-customized") == "true":
                    col_dict["datatype_customized"] = True
                if col.get("default-format"):
                    col_dict["default_format"] = col.get("default-format")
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
                col_dict = {k: v for k, v in col_dict.items() if v is not None}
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

        # Drill-paths / Hierarchies
        drill_paths = elem.find("drill-paths")
        if drill_paths is not None:
            hierarchies = []
            for dp in drill_paths.findall("drill-path"):
                h_name = dp.get("name")
                fields = [f.text.strip() for f in dp.findall("field") if f.text and f.text.strip()]
                hierarchies.append({"name": h_name, "fields": fields})
            if hierarchies:
                data["hierarchies"] = hierarchies

        # Folders
        folders = [self._elem_to_dict(f) for f in elem.findall("folder")]
        if folders:
            data["folders"] = folders

        # Extract
        ext_elem = elem.find("extract")
        if ext_elem is not None:
            if "object-id" in ext_elem.attrib:
                del ext_elem.attrib["object-id"]
            data["extract"] = self._elem_to_dict(ext_elem)

        # Layout
        layout_elem = elem.find("layout")
        if layout_elem is not None:
            if "dim-percentage" not in layout_elem.attrib:
                layout_elem.attrib["dim-percentage"] = "0.65"
            if "measure-percentage" not in layout_elem.attrib:
                layout_elem.attrib["measure-percentage"] = "0.35"
            data["layout"] = self._elem_to_dict(layout_elem)

        # Style
        style_elem = elem.find("style")
        if style_elem is not None:
            data["style"] = self._elem_to_dict(style_elem)

        # Semantic values
        sem_elem = elem.find("semantic-values")
        if sem_elem is not None:
            data["semantic_values"] = self._elem_to_dict(sem_elem)

        # Object Graph (logical relationships)
        og_elem = elem.find("object-graph")
        if og_elem is not None:
            data["object_graph"] = self._elem_to_dict(og_elem)

        # Data Source Tree (composable data sources)
        dst_elem = elem.find("data-source-tree")
        if dst_elem is not None:
            data["data_source_tree"] = self._elem_to_dict(dst_elem)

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

        # Relation (table, collection, join, or custom SQL)
        relation = conn.find("relation")
        if relation is not None:
            if list(relation):
                conn_data["relation"] = self._elem_to_dict(relation)
            else:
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
            calc_elem = col.find("calculation")
            if calc_elem is not None:
                p_data["formula"] = calc_elem.get("formula", "")

            alias_parent = col.find("aliases")
            if alias_parent is not None:
                aliases = {}
                for a in alias_parent.findall("alias"):
                    aliases[a.get("key", "")] = a.get("value")
                if aliases:
                    p_data["aliases"] = aliases

            range_elem = col.find("range")
            if range_elem is not None:
                p_data["range"] = {k: v for k, v in range_elem.attrib.items()}

            members_elem = col.find("members")
            if members_elem is not None:
                members = [m.get("value") for m in members_elem.findall("member") if m.get("value") is not None]
                p_data["allowable_values"] = members

            params.append({k: v for k, v in p_data.items() if v is not None})

        res = {"parameters": params}
        if ds.get("version"):
            res["version"] = ds.get("version")
        return res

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
            filters = [self._elem_to_dict(f) for f in view.findall("filter")]
            if filters:
                data["filters"] = filters

            # Shelf sorts
            shelf_sorts = view.find("shelf-sorts")
            if shelf_sorts is not None:
                data["shelf_sorts"] = self._elem_to_dict(shelf_sorts)

            # Slices (active filter column references)
            slices_elem = view.find("slices")
            if slices_elem is not None:
                slices = [c.text.strip() for c in slices_elem.findall("column") if c.text and c.text.strip()]
                if slices:
                    data["slices"] = slices

        # Table style
        style_elem = table.find("style")
        if style_elem is not None and len(list(style_elem)) > 0:
            data["style"] = self._elem_to_dict(style_elem)

        # Panes & Mark type & Encodings
        panes_elem = table.find("panes")
        if panes_elem is not None:
            panes_list = [self._elem_to_dict(p) for p in panes_elem.findall("pane")]
            if panes_list:
                data["panes"] = panes_list

            first_pane = panes_elem.find("pane")
            if first_pane is not None:
                mark = first_pane.find("mark")
                if mark is not None:
                    data["mark"] = mark.get("class", "automatic")

                enc_parent = first_pane.find("encodings")
                if enc_parent is not None:
                    encodings = {}
                    for enc in list(enc_parent):
                        encodings[enc.tag] = enc.get("column")
                    if encodings:
                        data["encodings"] = encodings

        # Layout options (e.g. titles)
        lo_elem = ws.find("layout-options")
        if lo_elem is not None:
            data["layout_options"] = self._elem_to_dict(lo_elem)

        simple_id = ws.find("simple-id")
        data["simple_id"] = normalize_uuid(simple_id.get("uuid") if simple_id is not None else None, ws.get("name", "Sheet"))

        return data

    def _parse_dashboard(self, dash: ET.Element) -> Dict[str, Any]:
        data: Dict[str, Any] = {"name": dash.get("name")}

        simple_id = dash.find("simple-id")
        data["simple_id"] = normalize_uuid(simple_id.get("uuid") if simple_id is not None else None, dash.get("name", "Dashboard"))

        dash_style = dash.find("style")
        if dash_style is not None and len(list(dash_style)) > 0:
            data["style"] = self._elem_to_dict(dash_style)

        size = dash.find("size")
        if size is not None:
            data["size"] = {k: v for k, v in size.attrib.items()}

        zones = dash.find("zones")
        if zones is not None:
            root_zone = zones.find("zone")
            if root_zone is not None:
                data["layout"] = self._parse_zone(root_zone)

        devicelayouts_elem = dash.find("devicelayouts")
        if devicelayouts_elem is not None:
            data["devicelayouts"] = self._elem_to_dict(devicelayouts_elem)

        return data

    def _parse_zone(self, zone: ET.Element) -> Dict[str, Any]:
        z_dict: Dict[str, Any] = {
            "type": zone.get("type-v2") or zone.get("type", "container"),
            "h": zone.get("h", "100000"),
            "w": zone.get("w", "100000"),
            "x": zone.get("x", "0"),
            "y": zone.get("y", "0"),
        }
        for k, v in zone.attrib.items():
            if k not in z_dict and k not in ("type", "type-v2"):
                z_dict[k] = v

        child_zones = []
        other_elements = []
        for child in list(zone):
            if child.tag == "zone":
                child_zones.append(self._parse_zone(child))
            elif child.tag == "formatted-text":
                runs = child.findall("run")
                if len(runs) == 1 and not runs[0].attrib and runs[0].text and "\n" not in runs[0].text:
                    z_dict["text"] = runs[0].text.strip()
                else:
                    other_elements.append(self._elem_to_dict(child))
            else:
                other_elements.append(self._elem_to_dict(child))

        if child_zones:
            z_dict["children"] = child_zones
        if other_elements:
            z_dict["zone_elements"] = other_elements

        return z_dict

    def _elem_to_dict(self, elem: ET.Element) -> Dict[str, Any]:
        res: Dict[str, Any] = {"tag": elem.tag, "attrib": dict(elem.attrib)}
        children = [self._elem_to_dict(c) for c in list(elem)]
        if children:
            res["children"] = children
        if not children and elem.text is not None:
            lines = [line.strip() for line in elem.text.splitlines() if line.strip()]
            if len(lines) > 1:
                res["text"] = "\n".join(lines)
            elif len(lines) == 1:
                res["text"] = lines[0]
            else:
                res["text"] = elem.text.strip()
        elif children and elem.text and elem.text.strip():
            res["text"] = elem.text.strip()
        return res


class DatasourceDecompiler:
    """Dedicated decompiler for Tableau Data Sources (.tds / .tdsx)."""

    @classmethod
    def from_file(cls, filepath: str, preserve_ids: bool = False) -> TableauDecompiler:
        return TableauDecompiler.from_file(filepath, preserve_ids=preserve_ids)

