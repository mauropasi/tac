"""Workbook compile pipeline orchestrator (DSL -> IR -> XML)."""

from __future__ import annotations

import os

from ...ir.schema import WorkbookIR
from .dsl_to_ir import workbook_dsl_to_ir
from .ir_to_xml import emit_workbook_ir


class WorkbookCompiler:
    """Dedicated compiler for Tableau Workbooks (.twb / .twbx)."""

    def __init__(self, input_dir: str):
        self.input_dir = input_dir

    def to_ir(self) -> WorkbookIR:
        """Parse and validate modular YAML specs into `WorkbookIR`."""
        if not self.input_dir or not os.path.isdir(self.input_dir):
            raise ValueError(f"WorkbookCompiler requires a directory path, got: '{self.input_dir}'")
        return workbook_dsl_to_ir(self.input_dir)

    def compile(self) -> str:
        """Compile modular YAML specs into canonical Tableau .twb XML string."""
        return emit_workbook_ir(self.to_ir())


__all__ = ["WorkbookCompiler"]
