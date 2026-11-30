"""Shared internal utilities (logging, XML canonicalization, AST codecs)."""

from .logger import get_logger, configure_logging
from .naming import (
    slugify,
    calc_slugify,
    resolve_formula_references,
    normalize_geographic_role_to_slug,
    normalize_slug_to_geographic_role,
    normalize_slug_to_aggregation,
    normalize_aggregation_to_slug,
)
from .xml_utils import (
    to_canonical_xml_string,
    strip_thumbnails,
    normalize_windows,
    normalize_uuid,
    canonicalize_element,
    format_xml,
    elem_to_dict,
    dict_to_elem,
)

__all__ = [
    "get_logger",
    "configure_logging",
    "to_canonical_xml_string",
    "strip_thumbnails",
    "normalize_windows",
    "normalize_uuid",
    "canonicalize_element",
    "format_xml",
    "elem_to_dict",
    "dict_to_elem",
]
