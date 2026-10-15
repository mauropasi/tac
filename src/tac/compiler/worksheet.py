"""Worksheet compiler implementation.

Synthesizes Tableau worksheet XML structures, mark encodings, shelves, and view dependencies.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict
from ..xml_normalizer import normalize_uuid


class WorksheetCompilerMixin:
    """Mixin providing worksheet compilation capabilities."""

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

        mark_class_map = {
            "automatic": "Automatic",
            "text": "Text",
            "icon": "Icon",
            "shape": "Shape",
            "rectangle": "Rectangle",
            "bar": "Bar",
            "gantt_bar": "GanttBar",
            "ganttbar": "GanttBar",
            "square": "Square",
            "circle": "Circle",
            "heatmap": "Heatmap",
            "polyline": "PolyLine",
            "line": "Line",
            "polygon": "Polygon",
            "area": "Area",
            "pie": "Pie",
            "multipolygon": "Multipolygon",
            "viz_extension": "VizExtension",
            "vizextension": "VizExtension",
        }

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
            raw_mark = str(ws_data.get("mark", "Automatic")).lower()
            mark.set("class", mark_class_map.get(raw_mark, "Automatic"))

            # Encodings
            encodings = ws_data.get("encodings", {})
            if encodings:
                enc_elem = ET.SubElement(pane, "encodings")
                for channel, col_ref in sorted(encodings.items()):
                    ch_elem = ET.SubElement(enc_elem, channel)
                    ch_elem.set("column", str(col_ref))

        for m_elem in panes.findall(".//mark"):
            m_cls = m_elem.get("class")
            if m_cls:
                m_elem.set("class", mark_class_map.get(m_cls.lower(), m_cls.title()))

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
