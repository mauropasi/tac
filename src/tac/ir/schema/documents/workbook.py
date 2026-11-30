"""Tableau Workbook Intermediate Representation (IR) Schema."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .datasource import DataSourceIR
from ..components.semantics import ParameterIR


@dataclass
class WorkbookIR:
    """Document IR representation of a complete Tableau Workbook (.twb)."""

    version: str = "18.1"
    original_version: Optional[str] = None
    source_build: Optional[str] = "2026.2.0 (20262.26.0101.0000)"
    source_platform: Optional[str] = None
    xml_base: Optional[str] = None
    change_manifest: List[str] = field(default_factory=list)
    preferences: Dict[str, Any] = field(default_factory=dict)
    style_theme: Optional[str] = None
    datasources: List[DataSourceIR] = field(default_factory=list)
    parameters: List[ParameterIR] = field(default_factory=list)
    parameters_data: Optional[Dict[str, Any]] = None
    actions: Dict[str, Any] = field(default_factory=dict)
    # Placeholders for v0.2 worksheets & dashboards
    worksheets: List[Dict[str, Any]] = field(default_factory=list)
    dashboards: List[Dict[str, Any]] = field(default_factory=list)
    windows: List[Dict[str, Any]] = field(default_factory=list)
    external: Dict[str, Any] = field(default_factory=dict)


# Backward-compatibility alias
TableauWorkbookIR = WorkbookIR
