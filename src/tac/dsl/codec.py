"""YAML serialization and deserialization engine.

Designed to output clean, deterministic, human-readable YAML with support
for multiline literal block scalars (e.g. for calculated field formulas)
without requiring external third-party dependencies (zero-dependency).
"""

import json
import re
from typing import Any, Dict, List, Union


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
        s in ("true", "false", "null", "~", "yes", "no", "on", "off") or
        re.match(r"^[-+]?[0-9]+(\.[0-9]*)?$", s) or
        s.startswith('"') or s.startswith("'") or s.endswith('"') or s.endswith("'") or
        any(c in s for c in ['"', "'", ":", "#", "[", "]", "{", "}", ",", "&", "*", "?", "|", ">", "!", "%", "@", "`", "^"]) or
        s.startswith(" ") or s.endswith(" ")
    )
    if needs_quotes:
        return json.dumps(s, ensure_ascii=False)
    return s


try:
    import ruamel.yaml as _ruamel_yaml
except ImportError:
    _ruamel_yaml = None

try:
    import yaml as _pyyaml
except ImportError:
    _pyyaml = None


def _normalize_yaml_scalars(obj: Any) -> Any:
    """Convert YAML-1.1 date/datetime scalars to ISO-8601 strings to match built-in parser."""
    import datetime

    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_normalize_yaml_scalars(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _normalize_yaml_scalars(v) for k, v in obj.items()}
    return obj


def load_yaml(yaml_str: str) -> Any:
    """Parse YAML / JSON string into Python objects.
    
    If ruamel.yaml or PyYAML is installed, delegates to standard parser.
    Otherwise uses built-in zero-dependency parser with block scalar (|) support.
    """
    cleaned = yaml_str.strip()
    if not cleaned:
        return None
    
    # Fast-path: try standard JSON
    try:
        return json.loads(yaml_str)
    except Exception:
        pass

    # Try standard ruamel.yaml / PyYAML if installed
    if _ruamel_yaml is not None:
        try:
            ryaml = _ruamel_yaml.YAML(typ="safe")
            res = ryaml.load(yaml_str)
            if res is not None:
                return _normalize_yaml_scalars(res)
        except Exception:
            pass
    elif _pyyaml is not None:
        try:
            res = _pyyaml.safe_load(yaml_str)
            if res is not None:
                return _normalize_yaml_scalars(res)
        except Exception:
            pass

    # Built-in zero-dependency line parser
    lines = yaml_str.split("\n")
    return _parse_yaml_lines(lines, 0)[0]


parse_yaml = load_yaml


def _parse_yaml_lines(lines: List[str], current_indent: int) -> tuple[Any, int]:
    """Recursive line parser for standard YAML structures."""
    i = 0
    result_dict: Dict[str, Any] = {}
    result_list: List[Any] = []
    mode = None  # 'dict' or 'list'

    while i < len(lines):
        raw_line = lines[i]
        stripped = raw_line.strip()
        
        # Skip empty lines and comments
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if indent < current_indent:
            break

        if stripped.startswith("- "):
            if mode is None:
                mode = "list"
            val_part = stripped[2:].strip()
            if not val_part:
                # Sub-block under list item
                sub_val, consumed = _parse_yaml_lines(lines[i+1:], indent + 2)
                result_list.append(sub_val)
                i += 1 + consumed
                continue
            k, v = _split_key_value(val_part)
            if v or val_part.endswith(":"):
                # Inline dict starting on list item
                k = _clean_key(k)
                item_dict = {}
                i += 1
                if v == "|":
                    block_lines = []
                    block_indent = None
                    while i < len(lines):
                        next_raw = lines[i]
                        if not next_raw.strip():
                            block_lines.append("")
                            i += 1
                            continue
                        next_indent = len(next_raw) - len(next_raw.lstrip(" "))
                        if block_indent is None:
                            if next_indent <= indent:
                                break
                            block_indent = next_indent
                        elif next_indent < block_indent:
                            break
                        block_lines.append(next_raw[block_indent:].rstrip() if next_raw.strip() else "")
                        i += 1
                    item_dict[k] = "\n".join(block_lines)
                elif not v:
                    next_indent = None
                    for line in lines[i:]:
                        if line.strip() and not line.strip().startswith("#"):
                            next_indent = len(line) - len(line.lstrip(" "))
                            break
                    if next_indent is not None and next_indent > indent:
                        sub_val, consumed = _parse_yaml_lines(lines[i:], next_indent)
                        item_dict[k] = sub_val
                        i += consumed
                    else:
                        item_dict[k] = None
                else:
                    item_dict[k] = _parse_scalar(v)

                # Parse subsequent sibling keys belonging to this dict item
                while i < len(lines):
                    next_raw = lines[i]
                    next_stripped = next_raw.strip()
                    if not next_stripped or next_stripped.startswith("#"):
                        i += 1
                        continue
                    next_indent = len(next_raw) - len(next_raw.lstrip(" "))
                    if next_indent <= indent or next_stripped.startswith("- "):
                        break
                    # Parse next keys
                    sub_dict, consumed = _parse_yaml_lines(lines[i:], next_indent)
                    if isinstance(sub_dict, dict):
                        item_dict.update(sub_dict)
                    i += consumed

                result_list.append(item_dict)
                continue
            else:
                result_list.append(_parse_scalar(val_part))
                i += 1
                continue
        elif ":" in stripped:
            if mode is None:
                mode = "dict"
            # Key-value pair
            key_part, val_part = _split_key_value(stripped)
            key = _clean_key(key_part)
            
            if val_part == "|":
                # Multiline block scalar
                block_lines = []
                block_indent = None
                j = i + 1
                while j < len(lines):
                    next_raw = lines[j]
                    if not next_raw.strip():
                        block_lines.append("")
                        j += 1
                        continue
                    next_indent = len(next_raw) - len(next_raw.lstrip(" "))
                    if block_indent is None:
                        if next_indent <= indent:
                            break
                        block_indent = next_indent
                    elif next_indent < block_indent:
                        break
                    block_lines.append(next_raw[block_indent:].rstrip() if next_raw.strip() else "")
                    j += 1
                result_dict[key] = "\n".join(block_lines)
                i = j
                continue
            elif not val_part:
                # Nested dict or list
                next_indent = None
                for line in lines[i+1:]:
                    if line.strip() and not line.strip().startswith("#"):
                        next_indent = len(line) - len(line.lstrip(" "))
                        break
                if next_indent is not None and next_indent > indent:
                    sub_val, consumed = _parse_yaml_lines(lines[i+1:], next_indent)
                    result_dict[key] = sub_val
                    i += 1 + consumed
                    continue
                else:
                    result_dict[key] = None
                    i += 1
                    continue
            else:
                result_dict[key] = _parse_scalar(val_part)
                i += 1
                continue
        else:
            i += 1

    if mode == "list":
        return result_list, i
    return result_dict, i


def _split_key_value(line: str) -> tuple[str, str]:
    """Split YAML line into key and value, respecting quoted keys that contain colons."""
    line = line.strip()
    if line.startswith('"'):
        idx = 1
        while idx < len(line):
            if line[idx] == '"' and line[idx - 1] != '\\':
                break
            idx += 1
        colon_idx = line.find(":", idx)
        if colon_idx != -1:
            return line[:colon_idx].strip(), line[colon_idx + 1:].strip()
        return line, ""
    elif line.startswith("'"):
        idx = 1
        while idx < len(line):
            if line[idx] == "'":
                break
            idx += 1
        colon_idx = line.find(":", idx)
        if colon_idx != -1:
            return line[:colon_idx].strip(), line[colon_idx + 1:].strip()
        return line, ""
    
    if ": " in line or line.endswith(":"):
        k, v = line.split(":", 1)
        return k.strip(), v.strip()
    return line, ""


def _clean_key(k: str) -> str:
    k = k.strip()
    if (k.startswith('"') and k.endswith('"')) or (k.startswith("'") and k.endswith("'")):
        try:
            return json.loads(k) if k.startswith('"') else k[1:-1]
        except Exception:
            return k[1:-1]
    return k


def _strip_inline_comment(val: str) -> str:
    val = val.strip()
    if not val:
        return val
    if val.startswith('"'):
        end_idx = val.find('"', 1)
        while end_idx != -1 and val[end_idx - 1] == '\\':
            end_idx = val.find('"', end_idx + 1)
        if end_idx != -1 and " #" in val[end_idx:]:
            return val[:end_idx + 1].strip()
    elif val.startswith("'"):
        end_idx = val.find("'", 1)
        if end_idx != -1 and " #" in val[end_idx:]:
            return val[:end_idx + 1].strip()
    elif " #" in val:
        val = val.split(" #", 1)[0].strip()
    return val


def _parse_scalar(val: str) -> Any:
    val = _strip_inline_comment(val)
    if val == "null" or val == "~":
        return None
    elif val == "true":
        return True
    elif val == "false":
        return False
    elif (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        try:
            return json.loads(val) if val.startswith('"') else val[1:-1]
        except Exception:
            return val[1:-1]
    elif val == "[]":
        return []
    elif val == "{}":
        return {}
    elif val.startswith("{") and val.endswith("}"):
        return _parse_flow_mapping(val)
    elif val.startswith("[") and val.endswith("]"):
        return _parse_flow_sequence(val)
    try:
        if "." in val:
            return float(val)
        return int(val)
    except ValueError:
        return val


def _parse_flow_mapping(val: str) -> Any:
    """Parse an inline YAML flow mapping such as {data_type: int, role: measure}."""
    try:
        parsed = json.loads(val)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass

    inner = val[1:-1].strip()
    if not inner:
        return {}

    items: List[str] = []
    buf: List[str] = []
    quote = None
    depth = 0
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in (chr(34), chr(39)):
            quote = ch
            buf.append(ch)
        elif ch in ("{", "["):
            depth += 1
            buf.append(ch)
        elif ch in ("}", "]"):
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        items.append("".join(buf).strip())

    result = {}
    for pair in items:
        if ":" in pair:
            k, v = pair.split(":", 1)
            result[_clean_key(k.strip())] = _parse_scalar(v.strip())
    return result


def _parse_flow_sequence(val: str) -> Any:
    """Parse an inline YAML flow sequence such as ["a", "b"] or [a, b, 1].

    Falls back to the raw string if the value is not a well-formed sequence
    (for example an unquoted bracketed identifier like [Calculation_123]).
    """
    try:
        parsed = json.loads(val)
        if isinstance(parsed, list):
            return parsed
    except ValueError:
        pass

    inner = val[1:-1]
    items: List[str] = []
    buf: List[str] = []
    quote = None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in (chr(34), chr(39)):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            items.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    items.append("".join(buf))

    # An unquoted single token starting with Calculation_ or Parameter_ is a Tableau internal identifier
    if len(items) == 1 and items[0].strip().startswith(("Calculation_", "Parameter_")):
        return val

    return [_parse_scalar(item.strip()) for item in items if item.strip()]
