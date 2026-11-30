"""Tableau naming conventions, slugification, and formula reference resolution."""

import re
from typing import Dict, Optional

# Standard Windows OLE DB / ADO Data Type Constants used by Tableau XML metadata-records.
# Reference: Microsoft OLE DB Programmer's Reference - DBTYPE Enumeration
DBTYPE_STR = "129"          # Variable-length string
DBTYPE_I4 = "20"            # 4-byte two's-complement integer
DBTYPE_R8 = "5"             # Double-precision floating-point number
DBTYPE_DATE = "7"           # Date stored as double (days since 30 Dec 1899)
DBTYPE_DBTIMESTAMP = "135"  # Combined date/time structure
DBTYPE_BOOL = "11"          # Boolean VARIANT_BOOL

# Mapping: (remote_type_ole_db, local_type_str, default_agg_str)
TABLEAU_TYPE_MAP = {
    "string": (DBTYPE_STR, "string", "Count"),
    "integer": (DBTYPE_I4, "integer", "Sum"),
    "int": (DBTYPE_I4, "integer", "Sum"),
    "real": (DBTYPE_R8, "real", "Sum"),
    "float": (DBTYPE_R8, "real", "Sum"),
    "number": (DBTYPE_R8, "real", "Sum"),
    "date": (DBTYPE_DATE, "date", "Year"),
    "datetime": (DBTYPE_DBTIMESTAMP, "datetime", "Year"),
    "boolean": (DBTYPE_BOOL, "boolean", "Count"),
    "bool": (DBTYPE_BOOL, "boolean", "Count"),
}


def slugify(value: str) -> str:
    """Convert string to clean, safe snake_case slug."""
    t = value.replace("+", "_plus").replace("-", "_").replace(".", "_")
    cleaned = re.sub(r"[^\w\s_]", "", t).strip().lower()
    return re.sub(r"[\s_]+", "_", cleaned).strip("_") or "item"


def calc_slugify(formula: str, caption: Optional[str] = None) -> str:
    """Create a human-friendly slug for a calculated field or group."""
    if caption:
        return slugify(caption)
    return slugify(formula)


def resolve_formula_references(formula: str, slug_to_id: Dict[str, str]) -> str:
    """Safely replace [slug] with target_id in formula without modifying comments or string literals.

    Tokens are scanned to distinguish line/block comments (//, /* */),
    string literals ('...', "..."), and bracketed field identifier tokens ([identifier] or [table].[identifier]).
    """
    if not formula or not slug_to_id:
        return formula

    pattern = re.compile(
        r"(//[^\n]*|/\*[\s\S]*?\*/|'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"|\[[^\]]+\](?:\.\[[^\]]+\])?)"
    )

    def replacer(match):
        token = match.group(0)
        # Comments and string literals: leave untouched
        if token.startswith(("//", "/*", "'", '"')):
            return token
        if token in slug_to_id:
            target = slug_to_id[token]
            return target if target.startswith("[") else f"[{target}]"
        inner = token[1:-1]
        if inner in slug_to_id:
            target = slug_to_id[inner]
            return target if target.startswith("[") else f"[{target}]"
        if token.startswith("[Parameters].[") and token.endswith("]"):
            p_part = token[len("[Parameters].") :]
            if p_part in slug_to_id:
                target = slug_to_id[p_part]
                return target if target.startswith("[") else f"[{target}]"
            p_inner = p_part[1:-1]
            if p_inner in slug_to_id:
                target = slug_to_id[p_inner]
                return target if target.startswith("[") else f"[{target}]"
        return token

    return pattern.sub(replacer, formula)


TABLEAU_GEOGRAPHIC_ROLE_MAP = {
    "country": "[Country].[Name]",
    "state": "[State].[Name]",
    "city": "[City].[Name]",
    "zip_code": "[ZipCode].[Name]",
    "postal_code": "[ZipCode].[Name]",
    "zip": "[ZipCode].[Name]",
    "county": "[County].[Name]",
    "area_code": "[AreaCode].[Name]",
    "cbsa_msa": "[CBSA_MSA].[Name]",
    "congressional_district": "[CongressionalDistrict].[Name]",
    "airport": "[Airport].[Name]",
    "latitude": "[Geographical].[Latitude]",
    "longitude": "[Geographical].[Longitude]",
}

REVERSE_GEOGRAPHIC_ROLE_MAP = {
    "[Country].[Name]": "country",
    "[Country].[ISO3166_2]": "country",
    "[Country].[ISO3166_1]": "country",
    "[State].[Name]": "state",
    "[City].[Name]": "city",
    "[ZipCode].[Name]": "zip_code",
    "[County].[Name]": "county",
    "[AreaCode].[Name]": "area_code",
    "[CBSA_MSA].[Name]": "cbsa_msa",
    "[CongressionalDistrict].[Name]": "congressional_district",
    "[Airport].[Name]": "airport",
    "[Geographical].[Latitude]": "latitude",
    "[Geographical].[Longitude]": "longitude",
}


def normalize_geographic_role_to_slug(raw_role: str) -> str:
    """Convert Tableau internal semantic-role string to clean human slug (e.g. '[City].[Name]' -> 'city')."""
    if not raw_role:
        return raw_role
    if raw_role in REVERSE_GEOGRAPHIC_ROLE_MAP:
        return REVERSE_GEOGRAPHIC_ROLE_MAP[raw_role]
    cleaned = raw_role.strip("[]")
    if "." in cleaned:
        first_part = cleaned.split(".")[0].strip("[]")
        slug = slugify(first_part)
        if slug in TABLEAU_GEOGRAPHIC_ROLE_MAP:
            return slug
    return slugify(cleaned)


def normalize_slug_to_geographic_role(slug: str) -> str:
    """Convert human slug to Tableau internal semantic-role string (e.g. 'city' -> '[City].[Name]')."""
    if not slug:
        return slug
    if slug.startswith("["):
        return slug
    clean_key = slug.lower().strip()
    if clean_key in TABLEAU_GEOGRAPHIC_ROLE_MAP:
        return TABLEAU_GEOGRAPHIC_ROLE_MAP[clean_key]
    return f"[{clean_key.title().replace(' ', '')}].[Name]"


TABLEAU_AGGREGATION_MAP = {
    "sum": "Sum",
    "avg": "Avg",
    "average": "Avg",
    "count": "Count",
    "countd": "CountD",
    "count_distinct": "CountD",
    "min": "Min",
    "max": "Max",
    "median": "Median",
    "attr": "Attribute",
    "attribute": "Attribute",
    "none": "None",
    "stdev": "Stdev",
    "stdevp": "StdevP",
    "var": "Var",
    "varp": "VarP",
}


def normalize_slug_to_aggregation(slug: str) -> str:
    """Normalize human aggregation slug (e.g. 'avg', 'countd') to Tableau C++ enum ('Avg', 'CountD')."""
    if not slug:
        return slug
    clean = str(slug).lower().strip()
    return TABLEAU_AGGREGATION_MAP.get(clean, slug.title())


def normalize_aggregation_to_slug(agg: str) -> str:
    """Normalize Tableau internal aggregation string to clean human slug (e.g. 'Avg' -> 'avg')."""
    if not agg:
        return agg
    return str(agg).lower().strip()


__all__ = [
    "TABLEAU_TYPE_MAP",
    "TABLEAU_GEOGRAPHIC_ROLE_MAP",
    "REVERSE_GEOGRAPHIC_ROLE_MAP",
    "TABLEAU_AGGREGATION_MAP",
    "slugify",
    "calc_slugify",
    "resolve_formula_references",
    "normalize_geographic_role_to_slug",
    "normalize_slug_to_geographic_role",
    "normalize_slug_to_aggregation",
    "normalize_aggregation_to_slug",
]

