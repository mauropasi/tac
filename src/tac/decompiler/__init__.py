"""Tableau Decompiler Pipelines (XML -> IR -> DSL)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional, Union

from ..bundler import ArchiveHelper
from .datasource.pipeline import DatasourceDecompiler
from .datasource.xml_to_ir import xml_to_ir
from .datasource.ir_to_dsl import ir_to_dsl
from .workbook.pipeline import WorkbookDecompiler
from .workbook.xml_to_ir import workbook_xml_to_ir
from .workbook.ir_to_dsl import workbook_ir_to_dsl


class TableauDecompiler:
    """Unified decompiler entrypoint for Data Sources (.tds) and Workbooks (.twb)."""

    def __init__(
        self,
        xml_content: str,
        assets: Optional[Dict[str, bytes]] = None,
        preserve_ids: bool = False,
    ):
        self.xml_content = xml_content
        self.assets = assets or {}
        self.preserve_ids = preserve_ids
        self.root = ET.fromstring(xml_content)

    @classmethod
    def from_file(
        cls,
        filepath: str,
        preserve_ids: bool = False,
    ) -> Union[WorkbookDecompiler, DatasourceDecompiler]:
        """Load a .tds or .twb (or packaged archive) and return the appropriate decompiler."""
        xml_content, assets, _ = ArchiveHelper.read_source(filepath)
        root = ET.fromstring(xml_content)
        tag = root.tag.lower()
        if tag == "workbook":
            return WorkbookDecompiler(
                xml_content, assets=assets, preserve_ids=preserve_ids, root=root
            )
        elif tag == "datasource":
            return DatasourceDecompiler(
                xml_content, assets=assets, preserve_ids=preserve_ids, root=root
            )
        else:
            raise ValueError(f"Unsupported XML root tag <{root.tag}> in {filepath}")

    def decompile(self, output_dir: str, format: str = "dsl") -> Dict[str, Any]:
        """Decompile into output directory delegating to the appropriate decompiler."""
        tag = self.root.tag.lower()
        if tag == "workbook":
            return WorkbookDecompiler(
                self.xml_content, assets=self.assets, preserve_ids=self.preserve_ids, root=self.root
            ).decompile(output_dir, format=format)
        elif tag == "datasource":
            return DatasourceDecompiler(
                self.xml_content, assets=self.assets, preserve_ids=self.preserve_ids, root=self.root
            ).decompile(output_dir, format=format)
        else:
            raise ValueError(f"Unsupported XML root tag <{self.root.tag}>.")


__all__ = [
    "TableauDecompiler",
    "DatasourceDecompiler",
    "xml_to_ir",
    "ir_to_dsl",
    "WorkbookDecompiler",
    "workbook_xml_to_ir",
    "workbook_ir_to_dsl",
]
