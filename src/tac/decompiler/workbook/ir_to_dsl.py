"""Workbook IR to DSL decompiler stage (WorkbookIR -> modular YAML specs)."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from ...dsl.codec import dump_yaml
from ...ir.schema import TableauWorkbookIR
from ...utils.naming import slugify
from ..datasource.ir_to_dsl import ir_to_dsl as datasource_ir_to_dsl


def workbook_ir_to_dsl(
    ir: TableauWorkbookIR,
    output_dir: str,
    preserve_ids: bool = False,
) -> Dict[str, Any]:
    """Emit modular YAML specifications for a `TableauWorkbookIR`."""
    os.makedirs(output_dir, exist_ok=True)
    created_files: List[str] = []

    # 1. Workbook metadata
    wb_meta: Dict[str, Any] = {
        "version": ir.version or "18.1",
        "original_version": ir.original_version,
        "source_build": ir.source_build,
        "source_platform": ir.source_platform,
        "xml_base": ir.xml_base,
    }
    wb_meta = {k: v for k, v in wb_meta.items() if v is not None}

    if ir.change_manifest:
        wb_meta["change_manifest"] = ir.change_manifest
    if ir.style_theme:
        wb_meta["style_theme"] = ir.style_theme
    if ir.preferences:
        wb_meta["preferences"] = ir.preferences
    if ir.actions:
        wb_meta["actions"] = ir.actions
    if ir.external:
        wb_meta["external"] = ir.external
    if ir.windows:
        wb_meta["windows"] = ir.windows

    meta_path = os.path.join(output_dir, "workbook.yaml")
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(dump_yaml(wb_meta) + "\n")
    created_files.append(meta_path)

    # 2. Datasources & Parameters
    ds_dir = os.path.join(output_dir, "datasources")
    os.makedirs(ds_dir, exist_ok=True)

    workbook_params: Dict[str, Any] = {}
    if ir.parameters_data:
        workbook_params = ir.parameters_data.get("parameters", {})
        param_path = os.path.join(ds_dir, "parameters.yaml")
        with open(param_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(ir.parameters_data) + "\n")
        created_files.append(param_path)

    for ds_ir in ir.datasources:
        ds_data = datasource_ir_to_dsl(
            ds_ir,
            preserve_ids=preserve_ids,
            workbook_params=workbook_params,
        )
        display_name = ds_ir.caption or ds_ir.xml_name or "datasource"
        slug = slugify(display_name) or "datasource"
        ds_path = os.path.join(ds_dir, f"{slug}.yaml")
        with open(ds_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(ds_data) + "\n")
        created_files.append(ds_path)

    # 3. Worksheets
    if ir.worksheets:
        ws_dir = os.path.join(output_dir, "worksheets")
        os.makedirs(ws_dir, exist_ok=True)
        for ws_data in ir.worksheets:
            ws_name = ws_data.get("name", "Untitled")
            slug = slugify(ws_name) or "sheet"
            ws_path = os.path.join(ws_dir, f"{slug}.yaml")
            with open(ws_path, "w", encoding="utf-8") as f:
                f.write(dump_yaml(ws_data) + "\n")
            created_files.append(ws_path)

    # 4. Dashboards
    if ir.dashboards:
        dash_dir = os.path.join(output_dir, "dashboards")
        os.makedirs(dash_dir, exist_ok=True)
        for dash_data in ir.dashboards:
            dash_name = dash_data.get("name", "Dashboard")
            slug = slugify(dash_name) or "dashboard"
            dash_path = os.path.join(dash_dir, f"{slug}.yaml")
            with open(dash_path, "w", encoding="utf-8") as f:
                f.write(dump_yaml(dash_data) + "\n")
            created_files.append(dash_path)

    return {"type": "workbook", "files": created_files}


__all__ = ["workbook_ir_to_dsl"]
