"""Tableau Workbook DSL Schema (placeholder for v0.2)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from ..base import StrictModel, Field


class WorkbookConfig(StrictModel):
    """Configuration for a Tableau Workbook specification (`workbook.yaml`)."""

    type: Optional[str] = "tableau_workbook"
    version: str = "18.1"
    original_version: Optional[str] = None
    source_build: Optional[str] = None
    source_platform: Optional[str] = None
    xml_base: Optional[str] = None
    change_manifest: List[str] = Field(default_factory=list)
    preferences: Dict[str, Any] = Field(default_factory=dict)
    style_theme: Optional[str] = None
    actions: Dict[str, Any] = Field(default_factory=dict)
    windows: List[Dict[str, Any]] = Field(default_factory=list)
    external: Dict[str, Any] = Field(default_factory=dict)
