"""YAML DSL Domain (syntax, validation, schemas, and naming)."""

from .codec import dump_yaml, load_yaml
from ..utils.naming import (
    slugify,
    calc_slugify,
    resolve_formula_references,
    normalize_geographic_role_to_slug,
    normalize_slug_to_geographic_role,
    normalize_slug_to_aggregation,
    normalize_aggregation_to_slug,
)
from .validator import (
    validate_datasource,
    validate_calculations,
    validate_spec_path,
    extract_formula_references,
)
from . import schema

__all__ = [
    "dump_yaml",
    "load_yaml",
    "slugify",
    "calc_slugify",
    "resolve_formula_references",
    "normalize_geographic_role_to_slug",
    "normalize_slug_to_geographic_role",
    "normalize_slug_to_aggregation",
    "normalize_aggregation_to_slug",
    "validate_datasource",
    "validate_calculations",
    "validate_spec_path",
    "extract_formula_references",
    "schema",
]
