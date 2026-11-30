"""Workbook DSL to IR compiler stage (YAML -> WorkbookIR)."""

from __future__ import annotations

import os
from typing import Any, Dict

from ...dsl.codec import load_yaml
from ...dsl.validator import validate_and_load_datasource
from ...ir.schema import WorkbookIR
from ..datasource.dsl_to_ir import dsl_to_ir


def workbook_dsl_to_ir(input_dir: str) -> WorkbookIR:
    """Parse a modular workbook directory into a `WorkbookIR`."""
    wb_meta_path = os.path.join(input_dir, "workbook.yaml")
    wb_meta: Dict[str, Any] = {}
    if os.path.exists(wb_meta_path):
        with open(wb_meta_path, "r", encoding="utf-8") as f:
            wb_meta = load_yaml(f.read()) or {}

    ir = WorkbookIR(
        version=str(wb_meta.get("version", "18.1")),
        original_version=str(wb_meta["original_version"]) if "original_version" in wb_meta else None,
        source_build=str(wb_meta.get("source_build") or "2026.2.0 (20262.26.0101.0000)"),
        source_platform=str(wb_meta["source_platform"]) if "source_platform" in wb_meta else None,
        xml_base=str(wb_meta["xml_base"]) if "xml_base" in wb_meta else None,
        change_manifest=list(wb_meta.get("change_manifest", [])),
        preferences=dict(wb_meta.get("preferences", {})),
        style_theme=str(wb_meta["style_theme"]) if "style_theme" in wb_meta else None,
        actions=dict(wb_meta.get("actions", {})),
        windows=list(wb_meta.get("windows", [])),
        external=dict(wb_meta.get("external", {})),
    )

    # 1. Parse Datasources and Parameters
    ds_dir = os.path.join(input_dir, "datasources")
    if os.path.exists(ds_dir):
        params_file = os.path.join(ds_dir, "parameters.yaml")
        if os.path.exists(params_file):
            with open(params_file, "r", encoding="utf-8") as f:
                ir.parameters_data = load_yaml(f.read())

        ds_files = sorted(f for f in os.listdir(ds_dir) if f.endswith(".yaml") and f != "parameters.yaml")
        for f_name in ds_files:
            with open(os.path.join(ds_dir, f_name), "r", encoding="utf-8") as f:
                ds_data = load_yaml(f.read())
            ds_model, val_errors = validate_and_load_datasource(ds_data)
            if val_errors:
                raise ValueError(
                    f"Datasource '{ds_data.get('name', 'unnamed')}' validation error: {'; '.join(val_errors)}"
                )
            ds_ir = dsl_to_ir(ds_model if ds_model is not None else ds_data)
            ir.datasources.append(ds_ir)

    # 2. Parse Worksheets (placeholders for v0.2)
    ws_dir = os.path.join(input_dir, "worksheets")
    if os.path.exists(ws_dir):
        for f_name in sorted(os.listdir(ws_dir)):
            if f_name.endswith(".yaml"):
                with open(os.path.join(ws_dir, f_name), "r", encoding="utf-8") as f:
                    ir.worksheets.append(load_yaml(f.read()) or {})

    # 3. Parse Dashboards (placeholders for v0.2)
    dash_dir = os.path.join(input_dir, "dashboards")
    if os.path.exists(dash_dir):
        for f_name in sorted(os.listdir(dash_dir)):
            if f_name.endswith(".yaml"):
                with open(os.path.join(dash_dir, f_name), "r", encoding="utf-8") as f:
                    ir.dashboards.append(load_yaml(f.read()) or {})

    return ir


__all__ = ["workbook_dsl_to_ir"]
