"""Workbook compiler implementation.

Handles workbook root packaging, manifest, preferences, styles, windows, and assembly
of datasources, worksheets, and dashboards.
"""

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional
from ..yaml_codec import load_yaml
from ..xml_normalizer import to_canonical_xml_string
from .calculation import CalculationCompilerMixin
from .datasource import DatasourceCompilerMixin
from .worksheet import WorksheetCompilerMixin
from .dashboard import DashboardCompilerMixin
from ..xml_codec import dict_to_elem


class WorkbookCompilerMixin:
    """Mixin providing workbook-level packaging and XML assembly capabilities."""

    def _dict_to_elem(self, d: Dict[str, Any], parent: ET.Element) -> None:
        dict_to_elem(d, parent)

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

        # 7. External (shapes and images)
        if "external" in wb_meta:
            ext_elem = ET.SubElement(root, "external")
            self._dict_to_elem(wb_meta["external"], ext_elem)

        return to_canonical_xml_string(root)


class TableauCompiler(
    WorkbookCompilerMixin,
    DatasourceCompilerMixin,
    CalculationCompilerMixin,
    WorksheetCompilerMixin,
    DashboardCompilerMixin,
):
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
