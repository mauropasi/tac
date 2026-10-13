"""Semantic and structural validator for Tableau as Code (TaC) specs.

Validates calculations, datasources, and referential integrity before compilation.
"""

import re
from typing import Any, Dict, List, Set, Union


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
                if formula.count("[") != formula.count("]"):
                    errors.append(f"Calculation '{slug}' has unmatched brackets in formula: {formula}")
                if formula.count("(") != formula.count(")"):
                    errors.append(f"Calculation '{slug}' has unmatched parentheses in formula: {formula}")

    elif isinstance(calculations, list):
        for idx, calc in enumerate(calculations):
            name = calc.get("name") or f"calc_{idx}"
            if name in seen_ids:
                errors.append(f"Duplicate calculation name '{name}' at index {idx}.")
            seen_ids.add(name)

    return errors


def validate_datasource(ds_data: Dict[str, Any]) -> List[str]:
    """Validate a datasource spec dictionary against Tier 2 semantic rules."""
    errors = []

    # 1. Calculation validations
    if "calculations" in ds_data:
        errors.extend(validate_calculations(ds_data["calculations"]))

    # 2. SEM-ID-001: Disjoint Field Slugs (columns and calculations must not collide)
    col_slugs: Set[str] = set()
    cols = ds_data.get("columns")
    if isinstance(cols, dict):
        col_slugs = set(cols.keys())
    elif isinstance(cols, list):
        for c in cols:
            n = c.get("name", "").strip("[]")
            if n:
                col_slugs.add(n)

    calc_slugs: Set[str] = set()
    calcs = ds_data.get("calculations")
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

    # 3. SEM-REF-001: Hierarchy field reference validity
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

    # 4. SEM-REF-002: Sets and Groups target field validity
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

    # 5. SEM-FLT-001: At most 1 filter per field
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
            with open(f_path, "r", encoding="utf-8") as f:
                data = load_yaml(f.read())
            if isinstance(data, dict):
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
                results[f_path] = []
        except Exception as e:
            results[f_path] = [f"Failed to parse YAML: {e}"]

    return results

