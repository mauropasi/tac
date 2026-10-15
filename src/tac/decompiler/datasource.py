"""Datasource decompiler implementation.

Handles parsing Tableau <datasource> elements into clean human-authored DSL specs
or legacy AST dictionaries.
"""

import os
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple, Union
from ..yaml_codec import dump_yaml, parse_yaml
from ..xml_codec import elem_to_dict
from ..naming import (
    normalize_geographic_role_to_slug,
    normalize_aggregation_to_slug,
)
from .calculation import (
    slugify,
    calc_slugify,
    resolve_formula_references,
    CalculationDecompilerMixin,
)


class DatasourceDecompilerMixin(CalculationDecompilerMixin):
    """Mixin providing datasource decompilation capabilities."""

    def _unpack_standalone_datasource(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
        """Unpack standalone .tds file into clean human-authored DSL spec."""
        ds_data = self._parse_datasource_dsl(self.root)
        ds_path = os.path.join(output_dir, "datasource.yaml")
        with open(ds_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(ds_data) + "\n")

        return {"type": "datasource", "files": [ds_path]}

    def _extract_folders_and_date_options(self, elem: ET.Element, data: Dict[str, Any]) -> Dict[str, str]:
        field_folder_map: Dict[str, str] = {}
        folders = []
        folder_nodes = elem.findall("folders-common/folder")
        if not folder_nodes:
            folder_nodes = elem.findall("folder")
        for f in folder_nodes:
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

        return field_folder_map

    def _extract_connection_and_cols_map(
        self, elem: ET.Element, data: Dict[str, Any]
    ) -> Tuple[Optional[ET.Element], Dict[str, str]]:
        conn_elem = elem.find("connection")
        cols_mapping: Dict[str, str] = {}
        if conn_elem is not None:
            nc_elem = conn_elem.find("named-connections/named-connection")
            if nc_elem is not None:
                inner = nc_elem.find("connection")
                if inner is not None:
                    c_type = inner.get("class", "generic")
                    if c_type == "excel":
                        c_type = "excel-direct"
                    elif c_type in ("text", "csv"):
                        c_type = "textscan"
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
                if c_type == "excel":
                    c_type = "excel-direct"
                elif c_type in ("text", "csv"):
                    c_type = "textscan"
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
        return conn_elem, cols_mapping

    def _extract_model_topology(
        self,
        elem: ET.Element,
        conn_elem: Optional[ET.Element],
        data: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], Dict[str, str]]:
        model_tables: Dict[str, Any] = {}
        obj_id_to_slug: Dict[str, str] = {}
        og_elem = elem.find("object-graph")
        if og_elem is not None:
            objects_elem = og_elem.find("objects")
            if objects_elem is not None:
                for obj in objects_elem.findall("object"):
                    obj_id = obj.get("id")
                    obj_caption = obj.get("caption")
                    table_slug = slugify(obj_caption) if obj_caption else (slugify(obj_id) if obj_id else "table")
                    if obj_id:
                        obj_id_to_slug[obj_id] = table_slug
                        obj_id_to_slug[f"[{obj_id}]"] = table_slug

                    props = obj.find("properties")
                    rel = props.find("relation") if props is not None else None
                    if rel is not None:
                        ps = self._parse_physical_relation(rel)
                    else:
                        ps = {"type": "table", "table_name": obj_caption or table_slug}
                    model_tables[table_slug] = {
                        "label": obj_caption or table_slug.replace("_", " ").title(),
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
                    left_tbl = obj_id_to_slug.get(left_tbl, slugify(left_tbl))
                    right_tbl = obj_id_to_slug.get(right_tbl, slugify(right_tbl))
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
                            if on_left.startswith('"') and on_left.endswith('"') and len(on_left) >= 2:
                                on_left = on_left[1:-1]
                            if on_right.startswith('"') and on_right.endswith('"') and len(on_right) >= 2:
                                on_right = on_right[1:-1]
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
        return model_tables, obj_id_to_slug

    def _extract_columns_and_calcs(
        self,
        elem: ET.Element,
        cols_mapping: Dict[str, str],
        model_tables: Dict[str, Any],
        obj_id_to_slug: Dict[str, str],
        field_folder_map: Dict[str, str],
    ) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, str]]:
        columns: Dict[str, Any] = {}
        calculations: Dict[str, Any] = {}
        raw_to_slug: Dict[str, str] = {}

        for col in elem.findall("column"):
            raw_name = col.get("name", "")
            datatype = col.get("datatype", "")
            if datatype == "table" or "__tableau_internal_object_id__" in raw_name:
                continue

            caption = col.get("caption")
            calc_elem = col.find("calculation")

            if calc_elem is not None:
                formula = calc_elem.get("formula", "").strip()
                if getattr(self, "preserve_ids", False):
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
                    if calc_elem.get("new-bin") == "true":
                        c_dict["new_bin"] = True
                    for extra_attr in ["decimals", "peg"]:
                        if calc_elem.get(extra_attr) is not None:
                            c_dict[extra_attr] = calc_elem.get(extra_attr)
                    if calc_elem.get("size-parameter"):
                        c_dict["size_parameter"] = calc_elem.get("size-parameter")
                    bin_elems = calc_elem.findall("bin")
                    if bin_elems:
                        bins_dict = {}
                        for b in bin_elems:
                            raw_b_val = b.get("value", "")
                            b_val = raw_b_val.strip()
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
                        c_dict["bins"] = bins_dict
                if caption:
                    c_dict["label"] = caption
                if calc_id:
                    c_dict["id"] = calc_id
                if raw_name in field_folder_map:
                    c_dict["folder"] = field_folder_map[raw_name]
                if col.get("hidden") == "true":
                    c_dict["hidden"] = True
                if col.get("aggregation"):
                    c_dict["aggregation"] = normalize_aggregation_to_slug(col.get("aggregation"))
                if col.get("default-format"):
                    c_dict["format"] = col.get("default-format")

                calculations[slug] = {k: v for k, v in c_dict.items() if v is not None}
            else:
                inner = raw_name.strip("[]")
                slug = slugify(caption or inner)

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
                        tbl_part = obj_id_to_slug.get(tbl_part, tbl_part)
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
                    c_dict["aggregation"] = normalize_aggregation_to_slug(col.get("aggregation"))
                if col.get("default-format"):
                    c_dict["format"] = col.get("default-format")
                if col.get("semantic-role"):
                    c_dict["geographic_role"] = normalize_geographic_role_to_slug(col.get("semantic-role"))

                alias_parent = col.find("aliases")
                if alias_parent is not None:
                    aliases = {}
                    for a in alias_parent.findall("alias"):
                        k = a.get("key", "").strip('"')
                        aliases[k] = a.get("value")
                    if aliases:
                        c_dict["aliases"] = aliases

                columns[slug] = {k: v for k, v in c_dict.items() if v is not None}

        # Build field mapping for rewriting formula calculation references and hierarchies
        for slug, c_info in columns.items():
            raw_to_slug[slug] = slug
            if "remote_name" in c_info:
                raw_to_slug[c_info["remote_name"]] = slug
                raw_to_slug[f"[{c_info['remote_name']}]"] = slug
            if "label" in c_info:
                raw_to_slug[c_info["label"]] = slug
                raw_to_slug[f"[{c_info['label']}]"] = slug
            if "name" in c_info:
                clean_n = c_info["name"].strip("[]")
                raw_to_slug[clean_n] = slug
                raw_to_slug[c_info["name"]] = slug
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

    def _extract_metadata_records(
        self,
        elem: ET.Element,
        columns: Dict[str, Any],
        calculations: Dict[str, Any],
        raw_to_slug: Dict[str, str],
    ) -> None:
        for mr in elem.findall(".//metadata-record"):
            if mr.get("class") == "column":
                loc_elem = mr.find("local-name")
                if loc_elem is None or not loc_elem.text:
                    continue
                raw_loc = loc_elem.text.strip("[]")
                rem_elem = mr.find("remote-name")
                rem_name = rem_elem.text if rem_elem is not None else raw_loc
                parent_elem = mr.find("parent-name")
                parent_tbl = parent_elem.text.strip("[]") if parent_elem is not None and parent_elem.text else None
                type_elem = mr.find("local-type")
                loc_type = type_elem.text if type_elem is not None else "string"
                agg_elem = mr.find("aggregation")
                agg = agg_elem.text if agg_elem is not None else None

                col_slug = slugify(raw_loc)
                if col_slug not in columns and col_slug not in calculations:
                    is_measure = (loc_type in ("real", "integer") and agg == "Sum")
                    c_dict = {
                        "data_type": loc_type,
                        "role": "measure" if is_measure else "dimension",
                        "type": "quantitative" if is_measure else "nominal",
                        "remote_name": rem_name,
                    }
                    if parent_tbl:
                        c_dict["table"] = parent_tbl
                    columns[col_slug] = c_dict
                    raw_to_slug[raw_loc] = col_slug
                    raw_to_slug[f"[{raw_loc}]"] = col_slug
                    raw_to_slug[rem_name] = col_slug
                    raw_to_slug[col_slug] = col_slug

    def _extract_datasource_parameters(
        self,
        elem: ET.Element,
        workbook_params: Optional[Dict[str, Any]],
        calculations: Dict[str, Any],
        raw_to_slug: Dict[str, str],
    ) -> Dict[str, Any]:
        parameters: Dict[str, Any] = {}
        for dep in elem.findall("datasource-dependencies"):
            if dep.get("datasource") == "Parameters":
                for col in dep.findall("column"):
                    p_slug, p_info = self._parse_single_parameter_column(col)
                    if p_slug and p_info:
                        base_slug = p_slug
                        cnt = 2
                        while p_slug in parameters:
                            p_slug = f"{base_slug}_{cnt}"
                            cnt += 1
                        parameters[p_slug] = p_info
                        raw_id = col.get("name", "")
                        caption = col.get("caption")
                        if raw_id:
                            raw_to_slug[raw_id] = p_slug
                            raw_to_slug[raw_id.strip("[]")] = p_slug
                            raw_to_slug[f"[Parameters].{raw_id}"] = p_slug
                            raw_to_slug[f"[Parameters].[{raw_id.strip('[]')}]"] = p_slug
                        if caption:
                            raw_to_slug[caption] = p_slug
                            raw_to_slug[f"[{caption}]"] = p_slug
                            raw_to_slug[f"[Parameters].[{caption}]"] = p_slug

        if workbook_params:
            for p_slug, p_info in workbook_params.items():
                p_id = p_info.get("id") or f"[{p_slug}]"
                p_lbl = p_info.get("label") or p_slug
                is_referenced = False
                for c_info in calculations.values():
                    formula = c_info.get("formula", "")
                    if p_id in formula or f"[Parameters].{p_id}" in formula or p_lbl in formula:
                        is_referenced = True
                        break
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

    def _extract_groups_and_sets(
        self,
        elem: ET.Element,
        raw_to_slug: Dict[str, str],
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        groups = {}
        sets = {}
        for g in elem.findall("group"):
            g_name = g.get("name", "").strip("[]")
            g_caption = g.get("caption")
            slug = calc_slugify(g_caption or g_name)
            if g.get("{http://www.tableausoftware.com/xml/user}ui-builder") == "filter-group" or g.get("user:ui-builder") == "filter-group":
                target_field = g.get("field", "").strip("[]")
                if not target_field:
                    for gf in g.iter("groupfilter"):
                        lvl = gf.get("level", "").strip("[]")
                        if lvl:
                            target_field = lvl
                            break
                        if gf.get("function") == "empty-level" and gf.get("member"):
                            target_field = gf.get("member", "").strip("[]")
                            break
                members = [m.get("value") for m in g.findall("member") if m.get("value") is not None]
                if not members:
                    members = [gf.get("member", "").strip('"') for gf in g.iter("groupfilter") if gf.get("function") == "member" and gf.get("member")]
                s_dict = {
                    "field": raw_to_slug.get(target_field, slugify(target_field) if target_field else ""),
                    "members": members,
                }
                if g_caption:
                    s_dict["label"] = g_caption
                if g.get("name"):
                    s_dict["id"] = g.get("name")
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
                    if not target_field:
                        for gf in g.iter("groupfilter"):
                            lvl = gf.get("level", "").strip("[]")
                            if lvl:
                                target_field = lvl
                                break
                    if target_field:
                        g_dict["field"] = raw_to_slug.get(target_field, target_field)
                    groups[slug] = g_dict
        return groups, sets

    def _extract_filters(self, elem: ET.Element, raw_to_slug: Dict[str, str]) -> Dict[str, Any]:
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
        return filters

    def _extract_hierarchies(self, elem: ET.Element, raw_to_slug: Dict[str, str]) -> Dict[str, Any]:
        hierarchies = {}
        drill_paths = elem.find("drill-paths")
        if drill_paths is not None:
            for dp in drill_paths.findall("drill-path"):
                h_name = dp.get("name", "Hierarchy")
                h_slug = slugify(h_name)
                h_fields = []
                for f in dp.findall("field"):
                    if f.text and f.text.strip():
                        raw_f = f.text.strip("[]")
                        h_fields.append(raw_to_slug.get(raw_f, slugify(raw_f)))
                hierarchies[h_slug] = {"label": h_name, "fields": h_fields}
        return hierarchies

    def _parse_datasource_dsl(self, elem: ET.Element, workbook_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Deconstruct a <datasource> into clean DSL schema v1 explicit specification."""
        ds_name = slugify(elem.get("formatted-name") or elem.get("caption") or elem.get("name") or "datasource")
        ds_label = elem.get("formatted-name") or elem.get("caption")
        data: Dict[str, Any] = {
            "name": ds_name,
            "version": elem.get("version", "1.0"),
        }
        if elem.get("name"):
            data["id"] = elem.get("name")
        if ds_label:
            data["label"] = ds_label
            data["caption"] = ds_label

        field_folder_map = self._extract_folders_and_date_options(elem, data)
        conn_elem, cols_mapping = self._extract_connection_and_cols_map(elem, data)
        model_tables, obj_id_to_slug = self._extract_model_topology(elem, conn_elem, data)
        columns, calculations, raw_to_slug = self._extract_columns_and_calcs(
            elem, cols_mapping, model_tables, obj_id_to_slug, field_folder_map
        )
        self._extract_metadata_records(elem, columns, calculations, raw_to_slug)
        parameters = self._extract_datasource_parameters(elem, workbook_params, calculations, raw_to_slug)

        # Rewrite formulas using human-readable field slugs
        for calc_info in calculations.values():
            if "formula" in calc_info:
                calc_info["formula"] = resolve_formula_references(calc_info["formula"], raw_to_slug)

        if columns:
            data["columns"] = columns
        if calculations:
            data["calculations"] = calculations
        if parameters:
            data["parameters"] = parameters

        groups, sets = self._extract_groups_and_sets(elem, raw_to_slug)
        if sets:
            data["sets"] = sets
        if groups:
            data["groups"] = groups

        filters = self._extract_filters(elem, raw_to_slug)
        if filters:
            data["filters"] = filters

        hierarchies = self._extract_hierarchies(elem, raw_to_slug)
        if hierarchies:
            data["hierarchies"] = hierarchies

        ext_elem = elem.find("extract")
        if ext_elem is not None:
            ext_dict: Dict[str, Any] = {
                "enabled": ext_elem.get("enabled", "true").lower() in ("true", "yes", "1")
            }
            if ext_elem.get("units"):
                ext_dict["units"] = ext_elem.get("units")
            if ext_elem.get("count") and ext_elem.get("count") != "-1":
                try:
                    ext_dict["count"] = int(ext_elem.get("count"))
                except ValueError:
                    pass
            conn_child = ext_elem.find("connection")
            if conn_child is not None and conn_child.get("dbname"):
                ext_dict["database"] = conn_child.get("dbname")
            data["extract"] = ext_dict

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
                        raw_left = sub_exprs[0].get("op", "")
                        raw_right = sub_exprs[1].get("op", "")
                        left_parts = [p.strip("[]").strip('"') for p in raw_left.split(".") if p]
                        right_parts = [p.strip("[]").strip('"') for p in raw_right.split(".") if p]
                        on_left = left_parts[-1] if left_parts else raw_left.strip("[]").strip('"')
                        on_right = right_parts[-1] if right_parts else raw_right.strip("[]").strip('"')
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


