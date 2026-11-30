"""Tableau Hyper extract schema."""

from __future__ import annotations

from typing import Dict, Literal, Optional
from ..base import (
    StrictModel,
    ExtractUnits,
    Field,
    model_validator,
)
from .semantics import FilterItem


class ExtractRefresh(StrictModel):
    """Hyper extract refresh mechanics."""

    type: Literal["full", "incremental"] = Field(
        "full", description="Refresh strategy: full | incremental"
    )
    increment_key: Optional[str] = Field(
        None, description="Field slug used for incremental delta tracking"
    )

    @model_validator(mode="after")
    def validate_increment_key(self) -> ExtractRefresh:
        if self.type == "incremental" and not self.increment_key:
            raise ValueError(
                "extract.refresh.increment_key is required when refresh.type is 'incremental'."
            )
        return self


class Extract(StrictModel):
    """Tableau Hyper extract settings."""

    enabled: bool = Field(True, description="Enable extract mode vs live query")
    storage: Literal["logical", "physical"] = Field(
        "logical", description="Extract data storage: logical | physical"
    )
    database: Optional[str] = Field(
        None,
        description="Relative path to packaged .hyper extract file",
    )
    refresh: Optional[ExtractRefresh] = None
    units: Optional[ExtractUnits] = Field(
        None, description="Extract sampling units (records | percent)"
    )
    count: Optional[int] = Field(None, description="Extract sample count")
    filters: Dict[str, FilterItem] = Field(
        default_factory=dict,
        description="Extract-level filters applied when building the .hyper snapshot",
    )
