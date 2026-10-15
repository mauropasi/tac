"""Worksheet decompiler implementation.

Parses Tableau worksheet XML into clean dictionary specifications.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict
from ..xml_normalizer import normalize_uuid


class WorksheetDecompilerMixin:
    """Mixin providing worksheet decompiler capabilities."""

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
                def _normalize_pane_marks(d: Any) -> None:
                    if isinstance(d, dict):
                        if d.get("tag") == "mark" and "attrib" in d and "class" in d["attrib"]:
                            d["attrib"]["class"] = str(d["attrib"]["class"]).lower()
                        for child in d.get("children", []):
                            _normalize_pane_marks(child)

                for p in panes_list:
                    _normalize_pane_marks(p)
                data["panes"] = panes_list

            first_pane = panes_elem.find("pane")
            if first_pane is not None:
                mark = first_pane.find("mark")
                if mark is not None:
                    data["mark"] = mark.get("class", "automatic").lower()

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
