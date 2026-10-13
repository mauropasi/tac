"""Semantic and structural validator for Tableau as Code (TaC) specs.

Validates calculations, datasources, and referential integrity before compilation.
"""

import re
from typing import Any, Dict, List, Optional, Set, Union


def _strip_comments_and_strings(expr: str) -> str:
    """Strip single-line comments, block comments, and quoted string literals from formula."""
    pattern = re.compile(r"(//[^\n]*|/\*[\s\S]*?\*/|'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\")")
    return pattern.sub("", expr)


def _check_delimiter_balance(expr: str) -> Optional[str]:
    """Check balanced nesting of (), [], and {} (for LOD expressions), ignoring comments & strings."""
    cleaned = _strip_comments_and_strings(expr)
    stack = []
    pairs = {')': '(', ']': '[', '}': '{'}
    for ch in cleaned:
        if ch in '([{':
            stack.append(ch)
        elif ch in ')]}':
            if not stack:
                return f"unmatched closing '{ch}'"
            top = stack.pop()
            if top != pairs[ch]:
                return f"mismatched '{top}' and '{ch}'"
    if stack:
        return f"unclosed '{stack[-1]}'"
    return None


def validate_calculations(calculations: Union[Dict[str, Any], List[Dict[str, Any]]]) -> List[str]:
    """Validate calculations for slug uniqueness, ID uniqueness, display name uniqueness, and syntax."""
    errors = []

    if not calculations:
        return errors

    seen_slugs: Set[str] = set()
    seen_ids: Set[str] = set()
    seen_names: Set[str] = set()

    if isinstance(calculations, dict):
        for slug, calc in calculations.items():
            # 1. Slug format validation
            if not re.match(r"^[a-zA-Z0-9_]+$", slug):
                errors.append(f"Invalid calculation slug '{slug}': slugs must contain only letters, numbers, and underscores.")

            if slug in seen_slugs:
                errors.append(f"Duplicate calculation slug '{slug}' declared.")
            seen_slugs.add(slug)

            # 2. Target compiled ID uniqueness
            if "id" in calc:
                target_id = str(calc["id"])
            elif "name" in calc and str(calc["name"]).startswith("["):
                target_id = str(calc["name"])
            else:
                target_id = f"[Calculation_{slug}]"

            if target_id in seen_ids:
                errors.append(f"Calculation slug '{slug}' resolves to duplicate ID '{target_id}'.")
            seen_ids.add(target_id)

            # 3. Display name uniqueness
            disp_name = calc.get("name") or calc.get("label") or calc.get("caption")
            if disp_name:
                disp_str = str(disp_name).strip()
                if disp_str in seen_names:
                    errors.append(f"Calculation '{slug}' has duplicate display name '{disp_str}'.")
                seen_names.add(disp_str)

            # 4. Formula bracket balance
            formula = calc.get("formula", "")
            if formula:
                balance_err = _check_delimiter_balance(formula)
                if balance_err:
                    errors.append(f"Calculation '{slug}' syntax error: {balance_err} in formula: {formula}")

    elif isinstance(calculations, list):
        for idx, calc in enumerate(calculations):
            name = calc.get("name") or f"calc_{idx}"
            if name in seen_ids:
                errors.append(f"Duplicate calculation name '{name}' at index {idx}.")
            seen_ids.add(name)

    return errors


def validate_datasource(ds_data: Dict[str, Any]) -> List[str]:
    """Validate a datasource spec dictionary against Tier 2 semantic rules and structural requirements."""
    errors = []

    # Parameter spec file
    if "parameters" in ds_data and not ds_data.get("columns") and not ds_data.get("connection") and not ds_data.get("model"):
        return errors

    # 1. Structural checks
    if not (ds_data.get("name") or ds_data.get("caption") or ds_data.get("formatted_name")):
        errors.append("Datasource missing required identifier ('name' or 'caption').")

    valid_roles = {"dimension", "measure"}
    valid_types = {"string", "int", "integer", "real", "float", "number", "date", "datetime", "bool", "boolean", "spatial"}

    cols = ds_data.get("columns")
    if isinstance(cols, dict):
        for c_slug, c_info in cols.items():
            if isinstance(c_info, dict):
                r = c_info.get("role")
                if r and str(r).lower() not in valid_roles:
                    errors.append(f"Column '{c_slug}' has invalid role '{r}'. Must be 'dimension' or 'measure'.")
                dt = c_info.get("data_type") or c_info.get("datatype")
                if dt and str(dt).lower() not in valid_types:
                    errors.append(f"Column '{c_slug}' has invalid data_type '{dt}'.")

    calcs = ds_data.get("calculations")
    if isinstance(calcs, dict):
        for c_slug, c_info in calcs.items():
            if isinstance(c_info, dict):
                calc_cls = c_info.get("class", "tableau")
                if calc_cls not in ("categorical-bin", "bin") and not c_info.get("formula"):
                    errors.append(f"Calculation '{c_slug}' is missing required field 'formula'.")
                r = c_info.get("role")
                if r and str(r).lower() not in valid_roles:
                    errors.append(f"Calculation '{c_slug}' has invalid role '{r}'. Must be 'dimension' or 'measure'.")
                dt = c_info.get("data_type") or c_info.get("datatype")
                if dt and str(dt).lower() not in valid_types:
                    errors.append(f"Calculation '{c_slug}' has invalid data_type '{dt}'.")

    model = ds_data.get("model")
    if isinstance(model, dict):
        tables = model.get("tables", {})
        if not tables:
            errors.append("Model defined but has no tables.")
        relationships = model.get("relationships", [])
        if isinstance(relationships, list):
            for idx, rel in enumerate(relationships):
                lt = rel.get("left_table")
                rt = rel.get("right_table")
                if not lt or lt not in tables:
                    errors.append(f"Relationship index {idx} references unknown left_table '{lt}'.")
                if not rt or rt not in tables:
                    errors.append(f"Relationship index {idx} references unknown right_table '{rt}'.")

    # 2. Calculation validations
    if "calculations" in ds_data:
        errors.extend(validate_calculations(ds_data["calculations"]))

    # 3. SEM-ID-001: Disjoint Field Slugs (columns and calculations must not collide)
    col_slugs: Set[str] = set()
    if isinstance(cols, dict):
        col_slugs = set(cols.keys())
    elif isinstance(cols, list):
        for c in cols:
            n = c.get("name", "").strip("[]")
            if n:
                col_slugs.add(n)

    calc_slugs: Set[str] = set()
    if isinstance(calcs, dict):
        calc_slugs = set(calcs.keys())
    elif isinstance(calcs, list):
        for c in calcs:
            n = (c.get("name") or c.get("id") or "").strip("[]")
            if n:
                calc_slugs.add(n)

    collisions = col_slugs.intersection(calc_slugs)
    if collisions:
        for col_name in sorted(collisions):
            errors.append(f"SEM-ID-001 Duplicate field slug: '{col_name}' declared in both columns and calculations.")

    all_field_slugs = col_slugs.union(calc_slugs)
    if isinstance(cols, dict):
        for s, c in cols.items():
            if isinstance(c, dict):
                for k in ["label", "name", "id", "remote_name"]:
                    v = c.get(k)
                    if v:
                        all_field_slugs.add(str(v).strip("[]"))
                        all_field_slugs.add(str(v))
    elif isinstance(cols, list):
        for c in cols:
            if isinstance(c, dict):
                for k in ["label", "name", "id", "caption", "remote_name"]:
                    v = c.get(k)
                    if v:
                        all_field_slugs.add(str(v).strip("[]"))
                        all_field_slugs.add(str(v))
    if isinstance(calcs, dict):
        for s, c in calcs.items():
            if isinstance(c, dict):
                for k in ["label", "name", "id", "caption"]:
                    v = c.get(k)
                    if v:
                        all_field_slugs.add(str(v).strip("[]"))
                        all_field_slugs.add(str(v))
    elif isinstance(calcs, list):
        for c in calcs:
            if isinstance(c, dict):
                for k in ["label", "name", "id", "caption"]:
                    v = c.get(k)
                    if v:
                        all_field_slugs.add(str(v).strip("[]"))
                        all_field_slugs.add(str(v))

    # Include physical warehouse fields from connection schema / metadata_records / cols_map
    conn = ds_data.get("connection", {})
    if isinstance(conn, dict):
        mr = conn.get("metadata_records", {})
        if isinstance(mr, dict):
            def _extract_mr_fields(node):
                if isinstance(node, dict):
                    tag = node.get("tag", "")
                    if tag in ("local-name", "remote-name", "remote-alias") and node.get("text"):
                        val = str(node["text"]).strip("[]")
                        all_field_slugs.add(val)
                        all_field_slugs.add(f"[{val}]")
                    for child in node.get("children", []):
                        _extract_mr_fields(child)
            _extract_mr_fields(mr)
        elif isinstance(mr, list):
            for rec in mr:
                if isinstance(rec, dict):
                    for k in ["local_name", "remote_name", "name"]:
                        if rec.get(k):
                            val = str(rec[k]).strip("[]")
                            all_field_slugs.add(val)
                            all_field_slugs.add(f"[{val}]")
        cols_map = conn.get("cols_map", {})
        if isinstance(cols_map, dict):
            for k, v in cols_map.items():
                all_field_slugs.add(str(k).strip("[]"))
                all_field_slugs.add(str(v).split(".")[-1].strip("[]"))

    # 4. SEM-REF-001: Hierarchy field reference validity
    hierarchies = ds_data.get("hierarchies")
    if isinstance(hierarchies, dict):
        for h_slug, h_data in hierarchies.items():
            for f in h_data.get("fields", []):
                clean_f = str(f).strip("[]")
                if clean_f not in all_field_slugs and f not in all_field_slugs:
                    errors.append(f"SEM-REF-001 Hierarchy '{h_slug}' references undeclared field '{f}'.")
    elif isinstance(hierarchies, list):
        for h in hierarchies:
            h_name = h.get("name", "unnamed")
            for f in h.get("fields", []):
                clean_f = str(f).strip("[]")
                if clean_f not in all_field_slugs and f not in all_field_slugs:
                    errors.append(f"SEM-REF-001 Hierarchy '{h_name}' references undeclared field '{f}'.")

    # 5. SEM-REF-002: Sets and Groups target field validity
    sets = ds_data.get("sets")
    if isinstance(sets, dict):
        for s_slug, s_data in sets.items():
            target_dim = s_data.get("field") or s_data.get("dimension")
            if target_dim and target_dim.strip("[]") not in all_field_slugs:
                errors.append(f"SEM-REF-002 Set '{s_slug}' targets undeclared field '{target_dim}'.")

    groups = ds_data.get("groups")
    if isinstance(groups, dict):
        for g_slug, g_data in groups.items():
            target_dim = g_data.get("field") or g_data.get("source_field")
            if target_dim and target_dim.strip("[]") not in all_field_slugs:
                errors.append(f"SEM-REF-002 Group '{g_slug}' targets undeclared field '{target_dim}'.")

    # 6. SEM-FLT-001: At most 1 filter per field
    filters = ds_data.get("filters")
    if isinstance(filters, dict):
        filtered_fields: Dict[str, str] = {}
        for f_slug, f_data in filters.items():
            target_f = f_data.get("field")
            if target_f:
                if target_f in filtered_fields:
                    errors.append(
                        f"SEM-FLT-001 Duplicate filter on field '{target_f}': declared in '{filtered_fields[target_f]}' and '{f_slug}'."
                    )
                else:
                    filtered_fields[target_f] = f_slug

    # 7. Physical relation integrity
    conn = ds_data.get("connection", {})
    if isinstance(conn, dict):
        rel = conn.get("relation")
        if isinstance(rel, dict):
            rel_type = rel.get("type") or rel.get("attrib", {}).get("type")
            if rel_type in ("join", "collection"):
                children = rel.get("children", [])
                if not children and "left" not in rel and "right" not in rel:
                    errors.append(f"Connection relation '{rel_type}' must not be empty (requires child relations or left/right tables).")

    # 8. Extract integrity
    ext = ds_data.get("extract")
    if isinstance(ext, dict):
        if "object-id" in ext or "object-id" in ext.get("attrib", {}):
            errors.append("Extract definition must not contain workbook-internal 'object-id' attribute.")

    # 9. Virtual column integrity
    cols_data = ds_data.get("columns", {})
    if isinstance(cols_data, dict):
        for c_slug, c_val in cols_data.items():
            if isinstance(c_val, dict):
                dt = c_val.get("datatype") or c_val.get("data_type")
                if dt == "table" or "__tableau_internal_object_id__" in str(c_val.get("name", "")):
                    errors.append(f"Column '{c_slug}' contains internal virtual column marker (datatype='{dt}').")
    elif isinstance(cols_data, list):
        for c in cols_data:
            if isinstance(c, dict):
                dt = c.get("datatype") or c.get("data_type")
                if dt == "table" or "__tableau_internal_object_id__" in str(c.get("name", "")):
                    errors.append(f"Column '{c.get('name')}' contains internal virtual column marker (datatype='{dt}').")

    return errors


def validate_spec_path(target_path: str) -> Dict[str, List[str]]:
    """Validate a YAML file or directory of specs and return a mapping of file -> errors."""
    import os
    from .yaml_codec import load_yaml

    results: Dict[str, List[str]] = {}

    if os.path.isfile(target_path):
        files_to_check = [target_path]
    elif os.path.isdir(target_path):
        files_to_check = []
        # Check for datasource.yaml
        ds_file = os.path.join(target_path, "datasource.yaml")
        if os.path.exists(ds_file):
            files_to_check.append(ds_file)

        # Check for datasources directory
        ds_dir = os.path.join(target_path, "datasources")
        if os.path.isdir(ds_dir):
            for fname in sorted(os.listdir(ds_dir)):
                if fname.endswith(".yaml"):
                    files_to_check.append(os.path.join(ds_dir, fname))

        if not files_to_check:
            # Check any top-level YAML files
            for fname in sorted(os.listdir(target_path)):
                if fname.endswith(".yaml"):
                    files_to_check.append(os.path.join(target_path, fname))
    else:
        results[target_path] = [f"Path '{target_path}' does not exist."]
        return results

    for f_path in files_to_check:
        try:
            if f_path.endswith((".tds", ".twb")):
                from .decompiler import TableauDecompiler
                decompiler = TableauDecompiler.from_file(f_path)
                data = decompiler._parse_datasource_dsl(decompiler.root)
            else:
                with open(f_path, "r", encoding="utf-8") as f:
                    data = load_yaml(f.read())
            if isinstance(data, dict):
                if not data:
                    results[f_path] = ["Specification must be a non-empty mapping/dictionary."]
                else:
                    # Run semantic validator
                    errs = validate_datasource(data)
                    # If pydantic is available, also run strict model validation
                    try:
                        from .schema.base import HAS_PYDANTIC
                        from .schema.datasource import DataSource
                        if HAS_PYDANTIC and ("columns" in data or "calculations" in data or "connection" in data):
                            DataSource.model_validate(data)
                    except Exception as pydantic_err:
                        errs.append(f"Schema validation error: {pydantic_err}")
                    results[f_path] = errs
            else:
                results[f_path] = ["Specification must be a non-empty mapping/dictionary."]
        except Exception as e:
            results[f_path] = [f"Failed to parse YAML: {e}"]

    return results

