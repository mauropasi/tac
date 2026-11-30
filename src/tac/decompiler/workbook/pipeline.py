"""Workbook decompile pipeline orchestrator (XML -> IR -> DSL)."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional

from ...bundler import ArchiveHelper
from ...ir.schema import WorkbookIR
from .xml_to_ir import workbook_xml_to_ir
from .ir_to_dsl import workbook_ir_to_dsl


class WorkbookDecompiler:
    """Dedicated decompiler for Tableau Workbooks (.twb / .twbx)."""

    def __init__(
        self,
        xml_content: str,
        assets: Optional[Dict[str, bytes]] = None,
        preserve_ids: bool = False,
        root: Optional[ET.Element] = None,
    ):
        self.xml_content = xml_content
        self.root = root if root is not None else ET.fromstring(xml_content)
        if self.root.tag.lower() != "workbook":
            raise ValueError(
                f"WorkbookDecompiler expected <workbook> root element, got <{self.root.tag}>."
            )
        self.assets = assets or {}
        self.preserve_ids = preserve_ids

    @classmethod
    def from_file(cls, filepath: str, preserve_ids: bool = False) -> "WorkbookDecompiler":
        """Load a .twb XML file or packaged .twbx archive into a WorkbookDecompiler."""
        xml_content, assets, _ = ArchiveHelper.read_source(filepath)
        return cls(xml_content, assets=assets, preserve_ids=preserve_ids)

    def to_ir(self) -> WorkbookIR:
        """Parse the `<workbook>` XML into an in-memory `WorkbookIR`."""
        return workbook_xml_to_ir(self.root, preserve_ids=self.preserve_ids)

    def decompile(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
        """Deconstruct workbook into modular YAML files and unpack assets."""
        os.makedirs(output_dir, exist_ok=True)
        if self.assets:
            ArchiveHelper.write_assets(self.assets, os.path.join(output_dir, "assets"))
        ir = self.to_ir()
        return workbook_ir_to_dsl(ir, output_dir, preserve_ids=self.preserve_ids)


__all__ = ["WorkbookDecompiler"]
