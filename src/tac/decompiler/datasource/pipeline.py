"""Datasource decompile pipeline orchestrator (XML -> IR -> DSL)."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional

from ...bundler import ArchiveHelper
from ...dsl.codec import dump_yaml
from ...dsl.schema import DataSourceSources, DataSourceSemantics
from ...ir.schema import DataSourceIR
from ...utils.xml_utils import strip_thumbnails
from .ir_to_dsl import ir_to_dsl
from .xml_to_ir import xml_to_ir


class DatasourceDecompiler:
    """Dedicated decompiler for Tableau Data Sources (.tds / .tdsx)."""

    def __init__(
        self,
        xml_content: str,
        assets: Optional[Dict[str, bytes]] = None,
        preserve_ids: bool = False,
        root: Optional[ET.Element] = None,
    ):
        self.xml_content = xml_content
        self.root = root if root is not None else ET.fromstring(xml_content)
        if self.root.tag.lower() != "datasource":
            raise ValueError(
                f"DatasourceDecompiler expected <datasource> root element, got <{self.root.tag}>."
            )
        self.assets = assets or {}
        self.preserve_ids = preserve_ids

    @classmethod
    def from_file(cls, filepath: str, preserve_ids: bool = False) -> "DatasourceDecompiler":
        """Load a .tds XML file or packaged .tdsx archive into a DatasourceDecompiler."""
        xml_content, assets, _ = ArchiveHelper.read_source(filepath)
        return cls(xml_content, assets=assets, preserve_ids=preserve_ids)

    def to_ir(self) -> DataSourceIR:
        """Parse the `<datasource>` XML into an in-memory `DataSourceIR`."""
        strip_thumbnails(self.root)
        return xml_to_ir(self.root)

    def to_dict(self, workbook_params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Decompile the `<datasource>` XML into an in-memory canonical YAML DSL dictionary."""
        return ir_to_dsl(
            self.to_ir(),
            preserve_ids=self.preserve_ids,
            workbook_params=workbook_params,
        )

    def decompile(self, output_dir: str, format: str = "dsl", single: bool = False) -> Dict[str, Any]:
        """Decompile into `sources.yaml` + `semantics.yaml` (or single `datasource.yaml` when `single=True`)."""
        os.makedirs(output_dir, exist_ok=True)
        if self.assets:
            ArchiveHelper.write_assets(self.assets, os.path.join(output_dir, "assets"))
        ds_data = self.to_dict()
        if single:
            ds_path = os.path.join(output_dir, "datasource.yaml")
            with open(ds_path, "w", encoding="utf-8") as f:
                f.write(dump_yaml(ds_data) + "\n")
            return {"type": "datasource", "files": [ds_path]}

        phys_data: Dict[str, Any] = {
            k: ds_data[k] for k in DataSourceSources.field_names() if k in ds_data
        }
        sem_data: Dict[str, Any] = {
            k: ds_data[k] for k in DataSourceSemantics.field_names() if k in ds_data
        }

        sources_path = os.path.join(output_dir, "sources.yaml")
        sem_path = os.path.join(output_dir, "semantics.yaml")
        with open(sources_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(phys_data) + "\n")
        with open(sem_path, "w", encoding="utf-8") as f:
            f.write(dump_yaml(sem_data) + "\n")
        return {"type": "datasource", "files": [sources_path, sem_path]}


__all__ = ["DatasourceDecompiler"]
