"""Database connection schema."""

from __future__ import annotations

from typing import Any, Dict, Optional
from ..base import (
    StrictModel,
    ConnectorType,
    AuthenticationMode,
    Field,
    AliasChoices,
    field_validator,
)


_CONNECTOR_SYNONYMS = {
    "google-drive": "googledrive",
    "google_drive": "googledrive",
    "googlesheets": "google-sheets",
    "google_sheets": "google-sheets",
    "cloudfile:googledrive-excel-direct": "google-sheets",
    "excel": "excel-direct",
    "csv": "textscan",
    "text": "textscan",
    "flatfile": "textscan",
    "postgresql": "postgres",
}


class Connection(StrictModel):
    """Database connection specifications."""

    type: ConnectorType = Field(
        ...,
        description="Database class: snowflake, postgres, bigquery, hyper, excel, csv, google_sheets",
    )
    server: Optional[str] = Field(None, description="Host server address")
    port: Optional[int] = Field(None, description="Connection port")
    warehouse: Optional[str] = Field(
        None, description="Compute warehouse (Snowflake)"
    )
    database: Optional[str] = Field(
        None,
        description="Target database name or file path",
    )
    schema_name: Optional[str] = Field(
        None,
        alias="schema",
        validation_alias=AliasChoices("schema", "schema_name"),
        description="Target database schema",
    )
    username: Optional[str] = Field(None, description="Service username")
    filename: Optional[str] = Field(
        None,
        description="Local or cloud file name",
    )
    file_id: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("file_id", "spreadsheet_id"),
        description="Cloud provider file identifier or spreadsheet ID",
    )
    sheet: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("sheet", "sheet_name", "worksheet"),
        description="Worksheet or tab name for spreadsheet connectors",
    )
    directory: Optional[str] = Field(None, description="Local directory path")
    path: Optional[str] = Field(None, description="File or resource path")
    authentication: Optional[AuthenticationMode] = Field(
        None, description="Authentication mode (oauth, sqlproxy, username-password, auth-none, sspi, azure-ad)"
    )
    initial_sql: Optional[str] = Field(
        None, description="Session initialization SQL"
    )
    custom_attributes: Dict[str, Any] = Field(
        default_factory=dict, description="Vendor connection parameters"
    )

    @field_validator("type", mode="before")
    @classmethod
    def normalize_type(cls, v: Any) -> Any:
        if isinstance(v, str):
            lower = v.strip().lower()
            return _CONNECTOR_SYNONYMS.get(lower, lower)
        return v

    @field_validator("authentication", mode="before")
    @classmethod
    def normalize_auth(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().lower()
        return v
