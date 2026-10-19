"""Workbook decompiler implementation.

Handles workbook root unpacking, document manifest extraction, and modular assembly of
datasources, worksheets, and dashboards.
"""

import os
import zipfile
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Union
from ..yaml_codec import dump_yaml, parse_yaml
from ..xml_normalizer import strip_thumbnails, normalize_windows
from .calculation import slugify, CalculationDecompilerMixin
from .datasource import DatasourceDecompilerMixin
from .worksheet import WorksheetDecompilerMixin
from .dashboard import DashboardDecompilerMixin
from ..xml_codec import elem_to_dict


class WorkbookDecompilerMixin:
    """Mixin providing workbook-level unpacking and generic element conversion."""

    def _elem_to_dict(self, elem: ET.Element) -> Dict[str, Any]:
        return elem_to_dict(elem)

    def _unpack_workbook(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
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

        workbook_params: Dict[str, Any] = {}
        datasources_elem = self.root.find("datasources")
        if datasources_elem is not None:
            for ds in datasources_elem.findall("datasource"):
                if ds.get("name") == "Parameters" or ds.get("role") == "parameter":
                    p_spec = self._parse_parameters_datasource(ds)
                    workbook_params = p_spec.get("parameters", {})
                    break

        if datasources_elem is not None:
            for ds in datasources_elem.findall("datasource"):
                ds_name = ds.get("name", "")
                ds_role = ds.get("role", "")
                formatted_name = ds.get("formatted-name") or ds.get("caption") or ds_name

                if ds_name == "Parameters" or ds_role == "parameter":
                    # Parameters spec
                    params_data = {"parameters": workbook_params}
                    if ds.get("version"):
                        params_data["version"] = ds.get("version")
                    param_path = os.path.join(ds_dir, "parameters.yaml")
                    with open(param_path, "w", encoding="utf-8") as f:
                        f.write(dump_yaml(params_data) + "\n")
                    created_files.append(param_path)
                else:
                    # Regular datasource spec
                    ds_data = self._parse_datasource_dsl(ds, workbook_params=workbook_params)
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


class TableauDecompiler(
    WorkbookDecompilerMixin,
    DatasourceDecompilerMixin,
    CalculationDecompilerMixin,
    WorksheetDecompilerMixin,
    DashboardDecompilerMixin,
):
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

    def decompile(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
        """Deconstruct document into output directory and return manifest of created artifacts."""
        os.makedirs(output_dir, exist_ok=True)
        strip_thumbnails(self.root)
        normalize_windows(self.root)

        # Write assets if present
        if self.assets:
            assets_dir = os.path.join(output_dir, "assets")
            assets_dir_abs = os.path.abspath(assets_dir)
            for rel_path, data in self.assets.items():
                target_asset = os.path.abspath(os.path.join(assets_dir, rel_path))
                if os.path.commonpath([assets_dir_abs, target_asset]) != assets_dir_abs:
                    raise ValueError(f"Security: archive asset '{rel_path}' attempts path traversal.")
                os.makedirs(os.path.dirname(target_asset), exist_ok=True)
                with open(target_asset, "wb") as f:
                    f.write(data)

        tag = self.root.tag.lower()
        if tag == "workbook":
            return self._unpack_workbook(output_dir, format=format)
        elif tag == "datasource":
            return self._unpack_standalone_datasource(output_dir, format=format)
        else:
            raise ValueError(f"Unsupported Tableau XML root tag: <{self.root.tag}>")


class DatasourceDecompiler:
    """Dedicated decompiler for Tableau Data Sources (.tds / .tdsx)."""

    @classmethod
    def from_file(cls, filepath: str, preserve_ids: bool = False) -> TableauDecompiler:
        return TableauDecompiler.from_file(filepath, preserve_ids=preserve_ids)
