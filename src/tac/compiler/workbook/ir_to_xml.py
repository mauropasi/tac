"""Workbook IR to XML compiler stage (WorkbookIR -> .twb XML)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, List

from ...ir.schema import TableauWorkbookIR
from ...utils.xml_utils import to_canonical_xml_string, dict_to_elem
from ..calculation import build_parameters_datasource
from ..datasource.ir_to_xml import emit_datasource_ir
from .worksheet import build_worksheet_elem
from .dashboard import build_dashboard_elem, extract_sheets_from_layout


def emit_workbook_ir(ir: TableauWorkbookIR) -> str:
    """Serialize a `TableauWorkbookIR` into canonical Tableau .twb XML."""
    root = ET.Element("workbook")
    root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
    root.set("version", ir.version or "18.1")
    if ir.original_version:
        root.set("original-version", str(ir.original_version))
    root.set("source-build", str(ir.source_build or "2026.2.0 (20262.26.0101.0000)"))
    if ir.source_platform:
        root.set("source-platform", str(ir.source_platform))
    if ir.xml_base:
        root.set("xml:base", str(ir.xml_base))

    # 1. Manifest
    if ir.change_manifest:
        manifest_elem = ET.SubElement(root, "document-format-change-manifest")
        for tag in ir.change_manifest:
            ET.SubElement(manifest_elem, tag)

    # 2. Preferences
    if ir.preferences:
        pref_elem = ET.SubElement(root, "preferences")
        dict_to_elem(ir.preferences, pref_elem)

    # 3. Style-theme
    if ir.style_theme:
        st_elem = ET.SubElement(root, "style-theme")
        st_elem.set("name", str(ir.style_theme))

    # 4. Datasources & Parameters
    datasources_elem = ET.SubElement(root, "datasources")
    if ir.parameters_data:
        build_parameters_datasource(ir.parameters_data, datasources_elem)

    for ds_ir in ir.datasources:
        ds_elem = ET.SubElement(datasources_elem, "datasource")
        if ds_ir.xml_name:
            ds_elem.set("name", ds_ir.xml_name)
        if ds_ir.caption:
            ds_elem.set("caption", ds_ir.caption)
        if ds_ir.inline:
            ds_elem.set("inline", "true")
        if ds_ir.version is not None:
            ds_elem.set("version", ds_ir.version)
        emit_datasource_ir(ds_ir, ds_elem, is_standalone=False)

    # 5. Actions
    if ir.actions:
        act_elem = ET.SubElement(root, "actions")
        dict_to_elem(ir.actions, act_elem)

    # 6. Worksheets
    sheet_names: List[str] = []
    worksheets_elem = ET.SubElement(root, "worksheets")
    for ws_data in ir.worksheets:
        build_worksheet_elem(ws_data, worksheets_elem)
        sheet_names.append(ws_data.get("name", "Sheet"))

    # 7. Dashboards
    dashboard_names: List[str] = []
    dash_sheets_map: Dict[str, List[str]] = {}
    if ir.dashboards:
        dashboards_elem = ET.SubElement(root, "dashboards")
        zone_id_counter = 1
        for dash_data in ir.dashboards:
            _, zone_id_counter = build_dashboard_elem(dash_data, dashboards_elem, zone_id_counter)
            d_name = dash_data.get("name", "Dashboard")
            dashboard_names.append(d_name)
            dash_sheets_map[d_name] = extract_sheets_from_layout(dash_data.get("layout", {}), sheet_names)

    # 8. Windows
    windows_elem = ET.SubElement(root, "windows")
    if ir.windows:
        for w_data in ir.windows:
            w_elem = ET.SubElement(windows_elem, "window")
            dict_to_elem(w_data, w_elem)
    else:
        for s_name in sheet_names:
            w_elem = ET.SubElement(windows_elem, "window")
            w_elem.set("class", "worksheet")
            w_elem.set("name", s_name)
            cards = ET.SubElement(w_elem, "cards")
            edge = ET.SubElement(cards, "edge")
            edge.set("name", "left")
            strip = ET.SubElement(edge, "strip")
            strip.set("size", "160")
            card1 = ET.SubElement(strip, "card")
            card1.set("type", "pages")
            card2 = ET.SubElement(strip, "card")
            card2.set("type", "filters")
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
            active = ET.SubElement(w_elem, "active")
            active.set("id", "-1")

    # 9. External
    if ir.external:
        ext_elem = ET.SubElement(root, "external")
        dict_to_elem(ir.external, ext_elem)

    return to_canonical_xml_string(root)


__all__ = ["emit_workbook_ir"]
