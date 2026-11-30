"""Workbook XML to IR decompiler stage (Tableau .twb XML -> WorkbookIR)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ...ir.schema import WorkbookIR
from ...utils.xml_utils import elem_to_dict, normalize_windows, strip_thumbnails
from ..calculation import parse_parameters_datasource
from ..datasource.xml_to_ir import xml_to_ir as datasource_xml_to_ir
from .worksheet import parse_worksheet
from .dashboard import parse_dashboard


def workbook_xml_to_ir(root: ET.Element, preserve_ids: bool = False) -> WorkbookIR:
    """Deconstruct a Tableau `<workbook>` XML element tree into a `WorkbookIR`."""
    if root.tag.lower() != "workbook":
        raise ValueError(f"workbook_xml_to_ir expected <workbook> root element, got <{root.tag}>.")

    strip_thumbnails(root)
    normalize_windows(root)

    ir = WorkbookIR(
        version=root.get("version", "18.1"),
        original_version=root.get("original-version"),
        source_build=root.get("source-build") or "2026.2.0 (20262.26.0101.0000)",
        source_platform=root.get("source-platform"),
        xml_base=root.get("xml:base"),
    )

    # 1. Manifest
    manifest = root.find("document-format-change-manifest")
    if manifest is not None:
        ir.change_manifest = [child.tag for child in list(manifest)]

    # 2. Preferences
    pref = root.find("preferences")
    if pref is not None and len(list(pref)) > 0:
        ir.preferences = elem_to_dict(pref)

    # 3. Style-theme
    st = root.find("style-theme")
    if st is not None and st.get("name"):
        ir.style_theme = st.get("name")

    # 4. Actions
    actions = root.find("actions")
    if actions is not None and len(list(actions)) > 0:
        ir.actions = elem_to_dict(actions)

    # 5. External
    ext = root.find("external")
    if ext is not None and len(list(ext)) > 0:
        ir.external = elem_to_dict(ext)

    # 6. Windows
    windows = root.find("windows")
    if windows is not None and len(list(windows)) > 0:
        ir.windows = [elem_to_dict(w) for w in windows.findall("window")]

    # 7. Datasources and Parameters
    datasources_elem = root.find("datasources")
    if datasources_elem is not None:
        for ds in datasources_elem.findall("datasource"):
            ds_name = ds.get("name", "")
            ds_role = ds.get("role", "")
            if ds_name == "Parameters" or ds_role == "parameter":
                ir.parameters_data = parse_parameters_datasource(ds, preserve_ids=preserve_ids)
            else:
                ds_ir = datasource_xml_to_ir(ds)
                ir.datasources.append(ds_ir)

    # 8. Worksheets
    worksheets_elem = root.find("worksheets")
    if worksheets_elem is not None:
        for ws in worksheets_elem.findall("worksheet"):
            ir.worksheets.append(parse_worksheet(ws))

    # 9. Dashboards
    dashboards_elem = root.find("dashboards")
    if dashboards_elem is not None:
        for dash in dashboards_elem.findall("dashboard"):
            ir.dashboards.append(parse_dashboard(dash))

    return ir


__all__ = ["workbook_xml_to_ir"]
