"""Tableau as Code (tac): BI as Code toolkit for Tableau Workbooks and Datasources."""

from .decompiler import TableauDecompiler, DatasourceDecompiler
from .compiler import TableauCompiler, DatasourceCompiler
from .archive_helper import ArchiveHelper
from .xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string, normalize_uuid
from .yaml_codec import dump_yaml, load_yaml
from .validator import validate_datasource, validate_calculations, validate_spec_path
from .logger import get_logger, configure_logging
from . import schema
from . import datasources

__version__ = "0.1.0"

__all__ = [
    "TableauDecompiler",
    "TableauCompiler",
    "DatasourceDecompiler",
    "DatasourceCompiler",
    "ArchiveHelper",
    "strip_thumbnails",
    "normalize_windows",
    "normalize_uuid",
    "to_canonical_xml_string",
    "dump_yaml",
    "load_yaml",
    "validate_datasource",
    "validate_calculations",
    "validate_spec_path",
    "get_logger",
    "configure_logging",
    "schema",
    "datasources",
]
