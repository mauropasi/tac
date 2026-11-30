"""Datasource compile pipeline orchestrator (DSL -> IR -> XML)."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional

from ...dsl.codec import load_datasource_dir, load_yaml
from ...dsl.validator import validate_and_load_datasource
from ...ir.schema import DataSourceIR
from ...utils.xml_utils import to_canonical_xml_string
from .dsl_to_ir import dsl_to_ir
from .ir_to_xml import emit_datasource_ir


class DatasourceCompiler:
    """Dedicated compiler for Tableau Data Sources (.tds / .tdsx)."""

    def __init__(self, input_dir: Optional[str] = None):
        self.input_dir = input_dir

    @staticmethod
    def _serialize_standalone_ir(ir: DataSourceIR, fallback_caption: Optional[str] = None) -> str:
        root = ET.Element("datasource")
        root.set("xmlns:user", "http://www.tableausoftware.com/xml/user")
        root.set("version", ir.version or "18.1")
        root.set("name", ir.xml_name)

        display_caption = ir.caption or fallback_caption
        if display_caption:
            root.set("caption", display_caption)
            root.set("formatted-name", display_caption)

        root.set("inline", "true")
        root.set("source-platform", ir.source_platform)

        emit_datasource_ir(ir, root, is_standalone=True)
        return to_canonical_xml_string(root)

    @classmethod
    def from_dict(cls, ds_data: Dict[str, Any]) -> str:
        """Compile an in-memory datasource spec dictionary directly into canonical .tds XML."""
        ds_model, val_errors = validate_and_load_datasource(ds_data)
        if val_errors:
            raise ValueError(
                f"Datasource '{ds_data.get('name', 'unnamed')}' validation error: {'; '.join(val_errors)}"
            )
        ir = dsl_to_ir(ds_model if ds_model is not None else ds_data)
        fallback = str(ds_data["name"]) if "name" in ds_data else None
        return cls._serialize_standalone_ir(ir, fallback_caption=fallback)

    def _load_spec_dict(self) -> Dict[str, Any]:
        if not self.input_dir:
            raise ValueError(
                "DatasourceCompiler requires a YAML file or spec directory path; "
                "use DatasourceCompiler.from_dict(spec) for in-memory dictionaries."
            )
        if os.path.isfile(self.input_dir):
            with open(self.input_dir, "r", encoding="utf-8") as f:
                return load_yaml(f.read())

        return load_datasource_dir(self.input_dir)

    def to_ir(self) -> DataSourceIR:
        """Validate and resolve the YAML datasource spec into a `DataSourceIR`."""
        ds_data = self._load_spec_dict()
        ds_model, val_errors = validate_and_load_datasource(ds_data)
        if val_errors:
            raise ValueError(
                f"Datasource '{ds_data.get('name', 'unnamed')}' validation error: {'; '.join(val_errors)}"
            )
        return dsl_to_ir(ds_model if ds_model is not None else ds_data)

    def compile(self) -> str:
        """Compile directory or single YAML spec into canonical .tds XML string."""
        return self.from_dict(self._load_spec_dict())


__all__ = ["DatasourceCompiler"]
