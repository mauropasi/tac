"""Tableau Compiler Pipelines (DSL -> IR -> XML)."""

from __future__ import annotations

import os

from .datasource.pipeline import DatasourceCompiler
from .datasource.dsl_to_ir import dsl_to_ir
from .datasource.ir_to_xml import emit_datasource_ir
from .workbook.pipeline import WorkbookCompiler
from .workbook.dsl_to_ir import workbook_dsl_to_ir
from .workbook.ir_to_xml import emit_workbook_ir
from ..utils.naming import resolve_formula_references


class TableauCompiler:
    """Unified compiler entrypoint for Data Sources (.tds) and Workbooks (.twb)."""

    def __init__(self, input_dir: str):
        self.input_dir = input_dir

    def compile(self) -> str:
        """Compile directory or single YAML spec into canonical Tableau XML string."""
        if os.path.isfile(self.input_dir):
            return DatasourceCompiler(self.input_dir).compile()

        wb_meta_path = os.path.join(self.input_dir, "workbook.yaml")
        ds_standalone_path = os.path.join(self.input_dir, "datasource.yaml")
        ds_sources_path = os.path.join(self.input_dir, "sources.yaml")

        if os.path.exists(wb_meta_path):
            return WorkbookCompiler(self.input_dir).compile()
        elif os.path.exists(ds_standalone_path) or os.path.exists(ds_sources_path):
            return DatasourceCompiler(self.input_dir).compile()
        else:
            raise FileNotFoundError(
                f"Directory '{self.input_dir}' must contain 'workbook.yaml', 'sources.yaml', or 'datasource.yaml'."
            )


__all__ = [
    "TableauCompiler",
    "DatasourceCompiler",
    "dsl_to_ir",
    "emit_datasource_ir",
    "WorkbookCompiler",
    "workbook_dsl_to_ir",
    "emit_workbook_ir",
    "resolve_formula_references",
]
