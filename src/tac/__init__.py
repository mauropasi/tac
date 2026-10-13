"""Tableau as Code (tac): BI as Code toolkit for Tableau Workbooks and Datasources."""

from .decompiler import TableauDecompiler
from .compiler import TableauCompiler
from .archive_helper import ArchiveHelper
from .xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string, normalize_uuid
from .yaml_codec import dump_yaml, load_yaml

__version__ = "0.1.0"

__all__ = [
    "TableauDecompiler",
    "TableauCompiler",
    "ArchiveHelper",
    "strip_thumbnails",
    "normalize_windows",
    "normalize_uuid",
    "to_canonical_xml_string",
    "dump_yaml",
    "load_yaml",
]
