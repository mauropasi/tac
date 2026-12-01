"""YAML serialization and deserialization engine.

Uses ruamel.yaml for parsing and outputs clean, deterministic, human-readable YAML
with support for multiline literal block scalars (e.g. for calculated field formulas).
"""

import datetime
import json
import re
from typing import Any, Dict, List, Union

from ruamel.yaml import YAML


_SLUG_MAP_CONTAINERS = frozenset({
    "models",
    "tables",
    "columns",
    "calculations",
    "parameters",
    "hierarchies",
    "sets",
    "groups",
    "filters",
    "aliases",
    "bins",
})


def load_datasource_dir(dir_path: str) -> Dict[str, Any]:
    """Load and deep-merge all `*.yaml` files in a datasource directory into one unified spec."""
    import os

    yaml_files = sorted(
        f for f in os.listdir(dir_path)
        if f.endswith((".yaml", ".yml")) and os.path.isfile(os.path.join(dir_path, f))
    )
    if not yaml_files:
        raise FileNotFoundError(f"Directory '{dir_path}' contains no YAML files.")

    merged: Dict[str, Any] = {}
    for fname in yaml_files:
        fpath = os.path.join(dir_path, fname)
        with open(fpath, "r", encoding="utf-8") as f:
            doc = load_yaml(f.read()) or {}
        if not isinstance(doc, dict):
            raise ValueError(f"'{fpath}' must be a YAML mapping/dictionary.")
        for k, v in doc.items():
            if k not in merged:
                merged[k] = v
            elif isinstance(merged[k], dict) and isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    if sub_k in merged[k]:
                        if isinstance(merged[k][sub_k], dict) and isinstance(sub_v, dict):
                            overlap = set(merged[k][sub_k]).intersection(sub_v)
                            if overlap:
                                raise ValueError(
                                    f"Duplicate key(s) {sorted(overlap)} under '{k}.{sub_k}' across YAML files in '{dir_path}'."
                                )
                            merged[k][sub_k].update(sub_v)
                        else:
                            raise ValueError(
                                f"Duplicate key '{k}.{sub_k}' across YAML files in '{dir_path}'."
                            )
                    else:
                        merged[k][sub_k] = sub_v
            elif isinstance(merged[k], list) and isinstance(v, list):
                merged[k].extend(v)
            else:
                raise ValueError(f"Duplicate top-level key '{k}' across YAML files in '{dir_path}'.")

    return merged


def dump_yaml(data: Any, indent_level: int = 0, parent_key: str = "") -> str:
    """Deterministically dump a Python object into formatted, human-readable YAML."""
    indent = "  " * indent_level

    if data is None:
        return "null"
    elif isinstance(data, bool):
        return "true" if data else "false"
    elif isinstance(data, (int, float)):
        return str(data)
    elif isinstance(data, str):
        return _dump_string(data, indent_level)
    elif isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, (dict, list)):
                child_dump = dump_yaml(item, indent_level + 1, parent_key=parent_key)
                # If child is a dict, we can inline the first key after '- '
                if isinstance(item, dict) and child_dump.startswith("  " * (indent_level + 1)):
                    first_line, *rest = child_dump[len("  " * (indent_level + 1)):].split("\n")
                    lines.append(f"{indent}- {first_line}")
                    for r in rest:
                        lines.append(r)
                else:
                    lines.append(f"{indent}-\n{child_dump}")
            else:
                lines.append(f"{indent}- {dump_yaml(item, indent_level + 1, parent_key=parent_key)}")
        return "\n".join(lines)
    elif isinstance(data, dict):
        if not data:
            return "{}"
        lines = []
        if parent_key in _SLUG_MAP_CONTAINERS:
            sorted_keys = sorted(str(k) for k in data.keys())
        else:
            sorted_keys = _sort_dict_keys(list(data.keys()), parent_key=parent_key)
        for key in sorted_keys:
            val = data[key]
            key_str = _format_key(str(key))
            if isinstance(val, (dict, list)):
                if not val:
                    val_str = "{}" if isinstance(val, dict) else "[]"
                    lines.append(f"{indent}{key_str}: {val_str}")
                else:
                    child_dump = dump_yaml(val, indent_level + 1, parent_key=str(key))
                    lines.append(f"{indent}{key_str}:\n{child_dump}")
            elif isinstance(val, str) and "\n" in val:
                lines.append(f"{indent}{key_str}: {_dump_string(val, indent_level)}")
            else:
                lines.append(f"{indent}{key_str}: {dump_yaml(val, indent_level + 1, parent_key=str(key))}")
        return "\n".join(lines)
    else:
        return str(data)


def _sort_dict_keys(keys: List[str], parent_key: str = "") -> List[str]:
    """Sort dictionary keys following the canonical 5-section schema ordering."""
    if parent_key in ("connection", "refresh", "join", "left", "right"):
        priority_order = [
            "type",
            "join_type",
            "server",
            "port",
            "warehouse",
            "database",
            "table_name",
            "schema",
            "username",
            "authentication",
            "initial_sql",
            "filename",
            "file_id",
            "directory",
            "path",
            "increment_key",
            "left",
            "right",
            "on_left",
            "on_right",
            "operator",
        ]
    else:
        priority_order = [
            # 1. Root identity & workbook config
            "name",
            "caption",
            "id",
            "version",
            "original_version",
            "source_build",
            "description",
            "date_options",
            "fiscal_year_start",
            "start_of_week",
            # 2. Connection & Extract
            "connection",
            "extract",
            "enabled",
            "database",
            "refresh",
            "increment_key",
            "units",
            "count",
            # 3. Tables, Relationships, Physical Models & Columns (top-down order)
            "tables",
            "model",
            "relationships",
            "models",
            "columns",
            "table_name",
            "schema",
            "query",
            "join",
            "left_table",
            "right_table",
            "left",
            "right",
            "using",
            "on_left",
            "on_right",
            "operator",
            "cardinality",
            "referential_integrity",
            # 4. Field & Entity properties
            "table",
            "field",
            "formula",
            "data_type",
            "datatype",
            "role",
            "type",
            "value",
            "domain_type",
            "range",
            "min",
            "max",
            "granularity",
            "allowable_values",
            "values",
            "members",
            "behavior",
            "aggregation",
            "format",
            "geographic_role",
            "folder",
            "label",
            "levels",
            "remote_name",
            "hidden",
            # 5. Semantic Layer sections & Workbook sections
            "folders",
            "hierarchies",
            "calculations",
            "parameters",
            "sets",
            "groups",
            "filters",
            "datasources",
        ]
    def key_rank(k: str):
        if k in priority_order:
            return (0, priority_order.index(k), k)
        return (1, 0, k)
    return sorted(keys, key=key_rank)


def _format_key(key: str) -> str:
    """Format dictionary key, adding quotes if necessary."""
    if re.match(r"^[a-zA-Z0-9_-]+$", key):
        return key
    return json.dumps(key, ensure_ascii=False)


def _dump_string(s: str, indent_level: int) -> str:
    """Format string, using literal block scalar '|' for multiline strings."""
    if "\n" in s:
        child_indent = "  " * (indent_level + 1)
        cleaned = s.rstrip("\n")
        indented_lines = [f"{child_indent}{line.rstrip()}" if line.strip() else "" for line in cleaned.split("\n")]
        return "|\n" + "\n".join(indented_lines)
    
    # Escape if special YAML characters are present or string looks like a number/bool
    needs_quotes = (
        not s or
        s in ("true", "false", "null", "~", "yes", "no", "on", "off", "=") or
        re.match(r"^[-+]?[0-9]+(\.[0-9]*)?$", s) or
        s.startswith('"') or s.startswith("'") or s.endswith('"') or s.endswith("'") or
        any(c in s for c in ['"', "'", ":", "#", "[", "]", "{", "}", ",", "&", "*", "?", "|", ">", "!", "%", "@", "`", "^"]) or
        s.startswith(" ") or s.endswith(" ")
    )
    if needs_quotes:
        return json.dumps(s, ensure_ascii=False)
    return s


def _normalize_yaml_scalars(obj: Any) -> Any:
    """Convert YAML-1.1 date/datetime scalars to ISO-8601 strings."""
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_normalize_yaml_scalars(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _normalize_yaml_scalars(v) for k, v in obj.items()}
    return obj


def load_yaml(yaml_str: str) -> Any:
    """Parse YAML / JSON string into Python objects using ruamel.yaml."""
    cleaned = yaml_str.strip()
    if not cleaned:
        return None

    # Fast-path: try standard JSON
    try:
        return json.loads(yaml_str)
    except Exception:
        pass

    ryaml = YAML(typ="safe")
    ryaml.constructor.add_constructor(
        "tag:yaml.org,2002:value",
        lambda loader, node: loader.construct_scalar(node),
    )
    res = ryaml.load(yaml_str)
    return _normalize_yaml_scalars(res)


parse_yaml = load_yaml
