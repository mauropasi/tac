"""Semantic and structural validator for Tableau as Code (TaC) specs.

Validates canonical schema compliance, calculations, datasources, and referential integrity before compilation.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Set, Tuple

if TYPE_CHECKING:
    from .schema import DataSource


SLUG_PATTERN = re.compile(r"^[a-zA-Z0-9_]+$")

_VALID_ROLES = {"dimension", "measure"}
_VALID_TYPES = {
    "string", "int", "integer", "real", "float", "number",
    "date", "datetime", "bool", "boolean", "spatial",
}
_VALID_CALC_CLASSES = {"tableau", "bin", "categorical-bin"}
_VALID_CONNECTOR_TYPES = {
    "snowflake",
    "postgres",
    "postgresql",
    "bigquery",
    "mysql",
    "hyper",
    "excel",
    "excel-direct",
    "csv",
    "text",
    "textscan",
    "flatfile",
    "google_sheets",
    "googledrive",
    "google-drive",
    "google_drive",
    "googlesheets",
    "google-sheets",
    "cloudfile:googledrive-excel-direct",
}
_VALID_OPERATORS = {"=", "!=", "<", ">", "<=", ">="}
_VALID_JOIN_TYPES = {"inner", "left", "right", "full"}
_VALID_AUTH_MODES = {"auth-none", "username-password", "oauth", "sqlproxy", "sspi", "azure-ad"}
_VALID_EXTRACT_UNITS = {"records", "percent"}

_COMMENT_AND_STRING_RE = re.compile(
    r"(//[^\n]*|/\*[\s\S]*?\*/|'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\")"
)

_FORMULA_TOKEN_RE = re.compile(
    r"(//[^\n]*|/\*[\s\S]*?\*/|'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"|\[[^\]]+\](?:\.\[[^\]]+\])?)"
)


def _strip_comments_and_strings(expr: str) -> str:
    """Strip single-line comments, block comments, and quoted string literals from formula."""
    return _COMMENT_AND_STRING_RE.sub("", expr)


def _check_delimiter_balance(expr: str) -> Optional[str]:
    """Check balanced nesting of (), [], and {} (for LOD expressions), ignoring comments & strings."""
    cleaned = _strip_comments_and_strings(expr)
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for ch in cleaned:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack:
                return f"unmatched closing '{ch}'"
            top = stack.pop()
            if top != pairs[ch]:
                return f"mismatched '{top}' and '{ch}'"
    if stack:
        return f"unclosed '{stack[-1]}'"
    return None


def extract_formula_references(expr: str) -> List[Tuple[Optional[str], str]]:
    """Extract (qualifier, field_name) pairs from bracketed references in a formula.

    Ignores tokens inside single-line comments, block comments, and string literals.
    Examples:
      - "[sales]" -> (None, "sales")
      - "[Parameters].[target_margin]" -> ("Parameters", "target_margin")
      - "[orders].[order_id]" -> ("orders", "order_id")
    """
    if not expr:
        return []
    refs: List[Tuple[Optional[str], str]] = []
    for match in _FORMULA_TOKEN_RE.finditer(expr):
        token = match.group(0)
        if token.startswith(("//", "/*", "'", '"')):
            continue
        if "].[" in token:
            left, right = token.split("].[", 1)
            qual = left.lstrip("[")
            field = right.rstrip("]")
            refs.append((qual, field))
        else:
            inner = token.strip("[]")
            if inner:
                refs.append((None, inner))
    return refs


def validate_calculations(calculations: Any) -> List[str]:
    """Validate calculations for slug uniqueness, ID uniqueness, display name uniqueness, and syntax."""
    errors: List[str] = []

    if not calculations:
        if calculations is not None and not isinstance(calculations, dict):
            errors.append("Top-level 'calculations' must be a mapping/dictionary keyed by calculation slug.")
        return errors

    if not isinstance(calculations, dict):
        return ["Top-level 'calculations' must be a mapping/dictionary keyed by calculation slug."]

    seen_slugs: Set[str] = set()
    seen_ids: Set[str] = set()
    seen_names: Set[str] = set()

    for slug, calc in calculations.items():
        if not SLUG_PATTERN.match(str(slug)):
            errors.append(
                f"SEM-ID-000 Invalid calculation slug '{slug}': slugs must contain only letters, numbers, and underscores."
            )

        if slug in seen_slugs:
            errors.append(f"Duplicate calculation slug '{slug}' declared.")
        seen_slugs.add(slug)

        if not isinstance(calc, dict):
            errors.append(f"Calculation '{slug}' must be a mapping/dictionary.")
            continue

        # Target compiled ID uniqueness
        if "id" in calc:
            target_id = str(calc["id"])
        else:
            target_id = f"[Calculation_{slug}]"

        if target_id in seen_ids:
            errors.append(f"Calculation slug '{slug}' resolves to duplicate ID '{target_id}'.")
        seen_ids.add(target_id)

        # Display name uniqueness
        disp_name = calc.get("label") or calc.get("caption")
        if disp_name:
            disp_str = str(disp_name).strip()
            if disp_str in seen_names:
                errors.append(f"Calculation '{slug}' has duplicate display name '{disp_str}'.")
            seen_names.add(disp_str)

        # Formula bracket balance
        formula = calc.get("formula", "")
        if formula:
            balance_err = _check_delimiter_balance(str(formula))
            if balance_err:
                errors.append(f"Calculation '{slug}' syntax error: {balance_err} in formula: {formula}")

    return errors


def _validate_formula_refs(
    formula: str,
    entity_kind: str,
    entity_slug: str,
    all_field_slugs: Set[str],
    all_param_slugs: Set[str],
    table_slugs: Set[str],
) -> List[str]:
    """Validate that all bracketed field/parameter references in a formula exist."""
    errs: List[str] = []
    builtin_fields = {"Number of Records", "number_of_records"}
    for qual, field_ref in extract_formula_references(formula):
        if field_ref in builtin_fields or qual == "__tableau_internal_object_id__":
            continue
        if qual and qual.lower() == "parameters":
            if field_ref not in all_param_slugs and f"[{field_ref}]" not in all_param_slugs:
                errs.append(
                    f"SEM-REF-003 {entity_kind} '{entity_slug}' formula references undeclared parameter '[Parameters].[{field_ref}]'."
                )
        elif qual:
            if qual not in table_slugs and qual not in all_field_slugs:
                errs.append(
                    f"SEM-REF-003 {entity_kind} '{entity_slug}' formula references unknown table qualifier '[{qual}]'."
                )
            if field_ref not in all_field_slugs and field_ref not in all_param_slugs:
                errs.append(
                    f"SEM-REF-003 {entity_kind} '{entity_slug}' formula references undeclared field '[{qual}].[{field_ref}]'."
                )
        else:
            if field_ref not in all_field_slugs and field_ref not in all_param_slugs:
                errs.append(
                    f"SEM-REF-003 {entity_kind} '{entity_slug}' formula references undeclared field '[{field_ref}]'."
                )
    return errs


def validate_and_load_datasource(
    ds_data: Dict[str, Any],
    run_schema_model: bool = True,
) -> Tuple[Optional[DataSource], List[str]]:
    """Validate a datasource spec dictionary and return `(normalized_model, errors)`."""
    if not isinstance(ds_data, dict) or not ds_data:
        return None, ["Specification must be a non-empty mapping/dictionary."]

    if _is_standalone_parameters_spec(ds_data):
        return None, _validate_standalone_parameters(ds_data)

    errors: List[str] = []

    _validate_root_and_connection(ds_data, errors)
    table_slugs, col_slugs, all_field_slugs, field_folders = _collect_and_validate_tables(
        ds_data, errors
    )
    all_param_slugs = _collect_and_validate_parameters(ds_data, errors)
    calc_slugs = _collect_and_validate_calculations(ds_data, all_field_slugs, field_folders, errors)

    for col_name in sorted(col_slugs.intersection(calc_slugs)):
        errors.append(f"SEM-ID-001 Duplicate field slug: '{col_name}' declared in both columns and calculations.")

    if not col_slugs and not calc_slugs:
        errors.append("Datasource must define at least one column or calculation.")

    _validate_relationships(ds_data, table_slugs, all_field_slugs, errors)
    _validate_extract_refresh(ds_data, all_field_slugs, errors)
    _validate_folders(ds_data, field_folders, errors)
    _validate_sets_and_groups(ds_data, all_field_slugs, all_param_slugs, table_slugs, errors)
    _validate_hierarchies(ds_data, all_field_slugs, errors)
    _validate_calculation_formulas(ds_data, all_field_slugs, all_param_slugs, table_slugs, errors)
    _validate_calculation_cycles(ds_data, calc_slugs, errors)
    _validate_filters(ds_data, all_field_slugs, all_param_slugs, table_slugs, errors)

    model: Optional[DataSource] = None
    if run_schema_model and not errors:
        try:
            from .schema import DataSource
            model = DataSource._from_semantically_validated(ds_data)
        except Exception as schema_err:
            errors.append(f"Schema validation error: {schema_err}")

    return model, errors


def validate_datasource(ds_data: Dict[str, Any], run_schema_model: bool = True) -> List[str]:
    """Validate a datasource spec dictionary against canonical schema and Tier 2 semantic rules."""
    _, errors = validate_and_load_datasource(ds_data, run_schema_model=run_schema_model)
    return errors


def _is_standalone_parameters_spec(ds_data: Dict[str, Any]) -> bool:
    return (
        "parameters" in ds_data
        and "models" not in ds_data
        and "columns" not in ds_data
        and "connection" not in ds_data
        and "connections" not in ds_data
        and "model" not in ds_data
        and "calculations" not in ds_data
    )


def _validate_standalone_parameters(ds_data: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    params = ds_data.get("parameters")
    if isinstance(params, dict):
        from .schema import Parameter
        for p_slug, p_val in params.items():
            if not SLUG_PATTERN.match(str(p_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid parameter slug '{p_slug}': slugs must contain only letters, numbers, and underscores."
                )
            if isinstance(p_val, dict):
                try:
                    Parameter.model_validate(p_val)
                except Exception as err:
                    errors.append(f"Parameter '{p_slug}' schema error: {err}")
            else:
                errors.append(f"Parameter '{p_slug}' must be a mapping/dictionary.")
    elif params is not None:
        errors.append("Top-level 'parameters' must be a mapping/dictionary keyed by parameter slug.")
    return errors


def _validate_root_and_connection(
    ds_data: Dict[str, Any],
    errors: List[str],
) -> None:
    if not (ds_data.get("name") or ds_data.get("caption") or ds_data.get("label")):
        errors.append("Datasource missing required identifier ('name' or 'caption').")

    conns_map = ds_data.get("connections")
    if conns_map is None and isinstance(ds_data.get("connection"), dict):
        conns_map = {"main": ds_data["connection"]}

    if not isinstance(conns_map, dict) or not conns_map:
        errors.append("Datasource must define a non-empty 'connections' mapping.")
        conns_map = {}
    else:
        for conn_slug, conn in conns_map.items():
            if not SLUG_PATTERN.match(str(conn_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid connection slug '{conn_slug}': slugs must contain only letters, numbers, and underscores."
                )
            if not isinstance(conn, dict) or not conn:
                errors.append(f"Connection '{conn_slug}' must be a non-empty mapping.")
                continue
            c_type = str(conn.get("type", "")).lower()
            if c_type and c_type not in _VALID_CONNECTOR_TYPES:
                errors.append(
                    f"Invalid connection type '{conn.get('type')}' on connection '{conn_slug}'. Supported types are: "
                    "snowflake, postgres, bigquery, mysql, hyper, excel, csv, google_drive, google_sheets."
                )
            auth = conn.get("authentication")
            if auth and str(auth).lower() not in _VALID_AUTH_MODES:
                errors.append(
                    f"Invalid authentication mode '{auth}' on connection '{conn_slug}'. Supported modes are: "
                    "auth-none, username-password, oauth, sqlproxy, sspi, azure-ad."
                )
            if c_type in (
                "googledrive",
                "google-drive",
                "google_drive",
                "cloudfile:googledrive-excel-direct",
                "google-sheets",
                "googlesheets",
                "google_sheets",
            ):
                file_id = conn.get("file_id") or conn.get("spreadsheet_id")
                if not file_id:
                    errors.append(
                        f"Google Drive connection '{conn_slug}' requires 'file_id' (Google Spreadsheet ID or Drive file ID)."
                    )

    if "model" in ds_data:
        errors.append(
            "Deprecated key 'model' is not permitted in canonical schema; declare 'tables' and 'relationships' at the top level."
        )
    ext = ds_data.get("extract")
    if isinstance(ext, dict):
        units = ext.get("units")
        if units and str(units).lower() not in _VALID_EXTRACT_UNITS:
            errors.append(
                f"Extract has invalid units '{units}'. Supported units are: records, percent."
            )

    models_map = ds_data.get("models")
    if not isinstance(models_map, dict) or not models_map:
        errors.append("Datasource must define a non-empty top-level 'models' mapping.")
    elif conns_map:
        for m_slug, m_info in models_map.items():
            if not isinstance(m_info, dict):
                continue
            m_type = str(m_info.get("type", "source_table")).lower()
            if m_type in ("source_table", "custom_sql"):
                m_conn = m_info.get("connection")
                if m_conn is not None:
                    if str(m_conn) not in conns_map:
                        errors.append(
                            f"Model '{m_slug}' references unknown connection '{m_conn}'."
                        )
                elif len(conns_map) > 1:
                    errors.append(
                        f"Model '{m_slug}' must specify 'connection' when datasource defines multiple connections."
                    )


def _collect_and_validate_tables(
    ds_data: Dict[str, Any],
    errors: List[str],
) -> Tuple[Set[str], Set[str], Set[str], List[Tuple[str, str, str]]]:
    tables_data = ds_data.get("models")
    table_bindings = ds_data.get("tables")
    table_slugs: Set[str] = set()
    col_slugs: Set[str] = set()
    all_field_slugs: Set[str] = set()
    field_folders: List[Tuple[str, str, str]] = []
    consumed_models: Set[str] = set()

    if isinstance(tables_data, dict):
        for t_slug, t_info in tables_data.items():
            if not SLUG_PATTERN.match(str(t_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid model slug '{t_slug}': slugs must contain only letters, numbers, and underscores."
                )
            table_slugs.add(t_slug)

            if not isinstance(t_info, dict):
                errors.append(f"Model '{t_slug}' must be a mapping/dictionary.")
                continue

            m_type = t_info.get("type", "source_table")
            valid_m_types = {"source_table", "custom_sql", "inner_join", "left_join", "right_join", "full_join", "union"}
            if m_type not in valid_m_types:
                errors.append(f"Model '{t_slug}' has invalid type '{m_type}'. Must be one of {sorted(valid_m_types)}.")

            if "columns" in t_info:
                errors.append(
                    f"Model '{t_slug}' cannot define 'columns'; declare columns in the top-level 'columns' mapping."
                )

            left_ref = t_info.get("left")
            right_ref = t_info.get("right")
            if isinstance(left_ref, str):
                consumed_models.add(left_ref)
                if left_ref not in tables_data:
                    errors.append(f"Model '{t_slug}' left references unknown model '{left_ref}'.")
            elif left_ref is not None:
                errors.append(f"Model '{t_slug}' left must be a model slug string.")
            if isinstance(right_ref, str):
                consumed_models.add(right_ref)
                if right_ref not in tables_data:
                    errors.append(f"Model '{t_slug}' right references unknown model '{right_ref}'.")
            elif right_ref is not None:
                errors.append(f"Model '{t_slug}' right must be a model slug string.")
            for sub in t_info.get("models") or []:
                if isinstance(sub, str):
                    consumed_models.add(sub)
                    if sub not in tables_data:
                        errors.append(f"Union model '{t_slug}' references unknown model '{sub}'.")

            if m_type == "source_table" and not (t_info.get("table_name") or t_info.get("table")):
                errors.append(f"Model '{t_slug}' (source_table) must specify 'table_name' (or 'table').")
            elif m_type == "custom_sql" and not t_info.get("query"):
                errors.append(f"Model '{t_slug}' (custom_sql) must specify 'query'.")
            elif m_type in ("inner_join", "left_join", "right_join", "full_join") and (not left_ref or not right_ref):
                errors.append(f"Model '{t_slug}' ({m_type}) must specify 'left' and 'right' model slugs.")
            elif m_type == "union" and not t_info.get("models"):
                errors.append(f"Model '{t_slug}' (union) must specify 'models' list.")

    table_slugs -= consumed_models

    if isinstance(table_bindings, dict):
        for tb_slug, tb_info in table_bindings.items():
            if not SLUG_PATTERN.match(str(tb_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid table slug '{tb_slug}': slugs must contain only letters, numbers, and underscores."
                )
            if tb_info is None:
                tb_info = {}
            elif not isinstance(tb_info, dict):
                errors.append(f"Table '{tb_slug}' must be a mapping/dictionary.")
                continue
            if "columns" in tb_info:
                errors.append(
                    f"Table '{tb_slug}' cannot define 'columns'; declare columns in the top-level 'columns' mapping."
                )
            m_ref = tb_info.get("model") or tb_slug
            if isinstance(tables_data, dict):
                if m_ref not in tables_data:
                    errors.append(f"Table '{tb_slug}' references unknown model '{m_ref}'.")
                elif m_ref in consumed_models:
                    errors.append(f"Table '{tb_slug}' references consumed intermediate model '{m_ref}'.")
            if tb_slug != m_ref:
                table_slugs.discard(m_ref)
            table_slugs.add(tb_slug)

    columns_data = ds_data.get("columns")
    if isinstance(columns_data, dict):
        seen_resolved_names: Set[str] = set()
        for c_slug, c_info in columns_data.items():
            if not SLUG_PATTERN.match(str(c_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid column slug '{c_slug}': slugs must contain only letters, numbers, and underscores."
                )
            col_slugs.add(c_slug)
            all_field_slugs.add(c_slug)
            all_field_slugs.add(f"[{c_slug}]")
            if not isinstance(c_info, dict):
                errors.append(f"Column '{c_slug}' must be a mapping/dictionary.")
                continue

            t_ref = c_info.get("table")
            if t_ref is not None:
                if str(t_ref) not in table_slugs:
                    errors.append(f"Column '{c_slug}' references unknown table '{t_ref}'.")
            elif len(table_slugs) > 1:
                errors.append(
                    f"Column '{c_slug}' must specify 'table' when datasource defines multiple tables."
                )

            resolved_name = str(c_info.get("label") or c_info.get("caption") or c_slug)
            if resolved_name in seen_resolved_names:
                errors.append(
                    f"SEM-ID-001 Duplicate Tableau field name '{resolved_name}' on column '{c_slug}': "
                    "override 'label' on one of the columns to disambiguate."
                )
            seen_resolved_names.add(resolved_name)
            col_slugs.add(resolved_name)

            dt = c_info.get("data_type")
            if not dt:
                errors.append(f"Column '{c_slug}' is missing required 'data_type'.")
            elif str(dt).lower() == "table" or "__tableau_internal_object_id__" in str(c_info.get("id", "")):
                errors.append(f"Column '{c_slug}' contains internal virtual column marker (datatype='{dt}').")
            elif str(dt).lower() not in _VALID_TYPES:
                errors.append(f"Column '{c_slug}' has invalid data_type '{dt}'.")
            r = c_info.get("role")
            if r and str(r).lower() not in _VALID_ROLES:
                errors.append(f"Column '{c_slug}' has invalid role '{r}'. Must be 'dimension' or 'measure'.")
            if c_info.get("folder"):
                field_folders.append(("Column", c_slug, str(c_info["folder"])))
            for k in ("label", "caption", "id", "remote_name"):
                v = c_info.get(k)
                if v:
                    clean_v = str(v).strip("[]")
                    all_field_slugs.add(clean_v)
                    all_field_slugs.add(str(v))
    elif columns_data is not None:
        errors.append("Top-level 'columns' must be a mapping/dictionary keyed by column slug.")

    return table_slugs, col_slugs, all_field_slugs, field_folders


def _collect_and_validate_parameters(
    ds_data: Dict[str, Any],
    errors: List[str],
) -> Set[str]:
    params = ds_data.get("parameters")
    all_param_slugs: Set[str] = set()
    if isinstance(params, dict):
        for p_slug, p_info in params.items():
            if not SLUG_PATTERN.match(str(p_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid parameter slug '{p_slug}': slugs must contain only letters, numbers, and underscores."
                )
            all_param_slugs.add(p_slug)
            all_param_slugs.add(f"[{p_slug}]")
            if isinstance(p_info, dict):
                for k in ("id", "label", "caption"):
                    v = p_info.get(k)
                    if v:
                        all_param_slugs.add(str(v).strip("[]"))
                        all_param_slugs.add(str(v))
    elif params is not None:
        errors.append("Top-level 'parameters' must be a mapping/dictionary keyed by parameter slug.")
    return all_param_slugs


def _collect_and_validate_calculations(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    field_folders: List[Tuple[str, str, str]],
    errors: List[str],
) -> Set[str]:
    calcs = ds_data.get("calculations")
    calc_slugs: Set[str] = set()
    if isinstance(calcs, dict):
        for c_slug, c_info in calcs.items():
            calc_slugs.add(c_slug)
            all_field_slugs.add(c_slug)
            all_field_slugs.add(f"[{c_slug}]")
            if isinstance(c_info, dict):
                calc_cls = str(c_info.get("class") or c_info.get("class_") or "tableau").lower()
                if calc_cls not in _VALID_CALC_CLASSES:
                    errors.append(
                        f"Calculation '{c_slug}' has invalid class '{calc_cls}'. Supported classes are: "
                        "tableau, bin, categorical-bin."
                    )
                elif calc_cls not in ("categorical-bin", "bin") and not c_info.get("formula"):
                    errors.append(f"Calculation '{c_slug}' is missing required field 'formula'.")
                r = c_info.get("role")
                if r and str(r).lower() not in _VALID_ROLES:
                    errors.append(f"Calculation '{c_slug}' has invalid role '{r}'. Must be 'dimension' or 'measure'.")
                dt = c_info.get("data_type")
                if dt and str(dt).lower() not in _VALID_TYPES:
                    errors.append(f"Calculation '{c_slug}' has invalid data_type '{dt}'.")
                if c_info.get("folder"):
                    field_folders.append(("Calculation", c_slug, str(c_info["folder"])))
                for k in ("label", "id", "caption"):
                    v = c_info.get(k)
                    if v:
                        all_field_slugs.add(str(v).strip("[]"))
                        all_field_slugs.add(str(v))

    if "calculations" in ds_data:
        errors.extend(validate_calculations(ds_data["calculations"]))

    return calc_slugs


def _validate_relationships(
    ds_data: Dict[str, Any],
    table_slugs: Set[str],
    all_field_slugs: Set[str],
    errors: List[str],
) -> None:
    from ..utils.naming import slugify as slugify_field_id

    def _is_formula_expr(val: str) -> bool:
        return any(ch in val for ch in ("(", ")", "[", "]", "+", "-", "*", "/", " "))

    def _is_declared_rel_col(col_ref: str) -> bool:
        if col_ref in all_field_slugs or slugify_field_id(col_ref) in all_field_slugs:
            return True
        if " (" in col_ref and col_ref.endswith(")"):
            base_col = col_ref.rsplit(" (", 1)[0]
            if base_col in all_field_slugs or slugify_field_id(base_col) in all_field_slugs:
                return True
        return False

    relationships = ds_data.get("relationships", [])
    if not isinstance(relationships, list):
        return
    for idx, rel in enumerate(relationships):
        if not isinstance(rel, dict):
            errors.append(f"Relationship index {idx} must be a mapping/dictionary.")
            continue
        lt = rel.get("left_table")
        rt = rel.get("right_table")
        if not lt or lt not in table_slugs:
            errors.append(f"SEM-REL-001 Relationship index {idx} references unknown left_table '{lt}'.")
        if not rt or rt not in table_slugs:
            errors.append(f"SEM-REL-001 Relationship index {idx} references unknown right_table '{rt}'.")
        op = rel.get("operator")
        if op and str(op) not in _VALID_OPERATORS:
            errors.append(
                f"Relationship index {idx} has invalid operator '{op}'. Supported operators are: =, !=, <, >, <=, >=."
            )
        card = rel.get("cardinality")
        if card and str(card).replace("-", "_").lower() not in {"one_to_one", "one_to_many", "many_to_one", "many_to_many"}:
            errors.append(
                f"Relationship index {idx} has invalid cardinality '{card}'."
            )
        ri = rel.get("referential_integrity")
        if ri and str(ri).lower() not in {"all", "some"}:
            errors.append(
                f"Relationship index {idx} has invalid referential_integrity '{ri}'."
            )
        on_left_raw = str(rel.get("on_left") or rel.get("using") or "")
        on_right_raw = str(rel.get("on_right") or rel.get("using") or "")
        on_left = on_left_raw.strip("[]")
        on_right = on_right_raw.strip("[]")
        if not on_left:
            errors.append(f"SEM-REL-002 Relationship index {idx} is missing 'on_left'.")
        elif _is_formula_expr(on_left_raw):
            bal_err = _check_delimiter_balance(on_left_raw)
            if bal_err:
                errors.append(f"SEM-REL-002 Relationship index {idx} on_left formula error: {bal_err}.")
        elif not _is_declared_rel_col(on_left):
            errors.append(
                f"SEM-REL-002 Relationship index {idx} on_left references undeclared column '{on_left}'."
            )
        if not on_right:
            errors.append(f"SEM-REL-002 Relationship index {idx} is missing 'on_right'.")
        elif _is_formula_expr(on_right_raw):
            bal_err = _check_delimiter_balance(on_right_raw)
            if bal_err:
                errors.append(f"SEM-REL-002 Relationship index {idx} on_right formula error: {bal_err}.")
        elif not _is_declared_rel_col(on_right):
            errors.append(
                f"SEM-REL-002 Relationship index {idx} on_right references undeclared column '{on_right}'."
            )


def _validate_extract_refresh(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    errors: List[str],
) -> None:
    extract_data = ds_data.get("extract")
    if not isinstance(extract_data, dict):
        return
    refresh_data = extract_data.get("refresh")
    if not isinstance(refresh_data, dict):
        return
    r_type = refresh_data.get("type", "full")
    inc_key = refresh_data.get("increment_key")
    if r_type == "incremental":
        if not inc_key:
            errors.append("SEM-EXT-001 Extract refresh type 'incremental' requires 'increment_key'.")
        elif str(inc_key).strip("[]") not in all_field_slugs:
            errors.append(
                f"SEM-EXT-001 Extract refresh increment_key '{inc_key}' references undeclared column."
            )


def _validate_folders(
    ds_data: Dict[str, Any],
    field_folders: List[Tuple[str, str, str]],
    errors: List[str],
) -> None:
    folders = ds_data.get("folders")
    if not isinstance(folders, list) or not folders:
        return
    seen_folders: Set[str] = set()
    for f_name in folders:
        if not isinstance(f_name, str):
            continue
        if f_name in seen_folders:
            errors.append(f"SEM-FLD-001 Duplicate folder '{f_name}' in top-level 'folders'.")
        seen_folders.add(f_name)
    if seen_folders:
        for kind, f_slug, f_folder in field_folders:
            if f_folder not in seen_folders:
                errors.append(
                    f"SEM-FLD-001 {kind} '{f_slug}' references folder '{f_folder}' which is not listed in top-level 'folders'."
                )


def _validate_hierarchies(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    errors: List[str],
) -> None:
    hierarchies = ds_data.get("hierarchies")
    if isinstance(hierarchies, dict):
        alias_to_slug: Dict[str, str] = {}
        for sec in ("columns", "calculations", "sets", "groups"):
            sec_map = ds_data.get(sec)
            if not isinstance(sec_map, dict):
                continue
            for item_slug, item_info in sec_map.items():
                alias_to_slug[str(item_slug)] = str(item_slug)
                if isinstance(item_info, dict):
                    for k in ("label", "caption", "id", "remote_name"):
                        v = item_info.get(k)
                        if v:
                            alias_to_slug.setdefault(str(v).strip("[]"), str(item_slug))

        seen_hierarchy_fields: Dict[str, str] = {}
        for h_slug, h_data in hierarchies.items():
            if not SLUG_PATTERN.match(str(h_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid hierarchy slug '{h_slug}': slugs must contain only letters, numbers, and underscores."
                )
            if not isinstance(h_data, dict):
                errors.append(f"Hierarchy '{h_slug}' must be a mapping/dictionary.")
                continue
            levels = h_data.get("levels") if "levels" in h_data else h_data.get("fields", [])
            if not levels or not isinstance(levels, list):
                errors.append(f"SEM-REF-001 Hierarchy '{h_slug}' must define a non-empty 'levels' list.")
                continue
            for f in levels:
                clean_f = str(f).strip("[]")
                if clean_f not in all_field_slugs and str(f) not in all_field_slugs:
                    errors.append(f"SEM-REF-001 Hierarchy '{h_slug}' references undeclared field '{f}'.")
                    continue
                canon = alias_to_slug.get(clean_f, clean_f)
                if canon in seen_hierarchy_fields:
                    if seen_hierarchy_fields[canon] == h_slug:
                        errors.append(
                            f"SEM-HIE-001 Duplicate field '{f}' in hierarchy '{h_slug}': "
                            "a field can appear at most once in a hierarchy."
                        )
                    else:
                        errors.append(
                            f"SEM-HIE-001 Field '{f}' appears in multiple hierarchies "
                            f"('{seen_hierarchy_fields[canon]}' and '{h_slug}'): "
                            "a field can only belong to a single hierarchy."
                        )
                else:
                    seen_hierarchy_fields[canon] = str(h_slug)
    elif hierarchies is not None:
        errors.append("Top-level 'hierarchies' must be a mapping/dictionary keyed by hierarchy slug.")


def _validate_sets_and_groups(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    all_param_slugs: Set[str],
    table_slugs: Set[str],
    errors: List[str],
) -> None:
    sets = ds_data.get("sets")
    if isinstance(sets, dict):
        for s_slug, s_data in sets.items():
            if not SLUG_PATTERN.match(str(s_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid set slug '{s_slug}': slugs must contain only letters, numbers, and underscores."
                )
            all_field_slugs.add(s_slug)
            all_field_slugs.add(f"[{s_slug}]")
            if not isinstance(s_data, dict):
                errors.append(f"Set '{s_slug}' must be a mapping/dictionary.")
                continue
            for k in ("id", "label", "caption"):
                v = s_data.get(k)
                if v:
                    all_field_slugs.add(str(v).strip("[]"))
                    all_field_slugs.add(str(v))
            target_dim = s_data.get("field") or s_data.get("dimension")
            if not target_dim:
                errors.append(f"SEM-REF-002 Set '{s_slug}' is missing required 'field'.")
            elif str(target_dim).strip("[]") not in all_field_slugs:
                errors.append(f"SEM-REF-002 Set '{s_slug}' targets undeclared field '{target_dim}'.")
            if "formula" not in s_data and "members" not in s_data:
                errors.append(f"Set '{s_slug}' must specify either 'formula' or 'members'.")
            s_formula = s_data.get("formula")
            if s_formula:
                bal_err = _check_delimiter_balance(str(s_formula))
                if bal_err:
                    errors.append(f"Set '{s_slug}' syntax error: {bal_err} in formula: {s_formula}")
                errors.extend(
                    _validate_formula_refs(str(s_formula), "Set", s_slug, all_field_slugs, all_param_slugs, table_slugs)
                )

    groups = ds_data.get("groups")
    if isinstance(groups, dict):
        for g_slug, g_data in groups.items():
            if not SLUG_PATTERN.match(str(g_slug)):
                errors.append(
                    f"SEM-ID-000 Invalid group slug '{g_slug}': slugs must contain only letters, numbers, and underscores."
                )
            all_field_slugs.add(g_slug)
            all_field_slugs.add(f"[{g_slug}]")
            if not isinstance(g_data, dict):
                errors.append(f"Group '{g_slug}' must be a mapping/dictionary.")
                continue
            for k in ("id", "label", "caption"):
                v = g_data.get(k)
                if v:
                    all_field_slugs.add(str(v).strip("[]"))
                    all_field_slugs.add(str(v))
            target_dim = g_data.get("field") or g_data.get("source_field")
            if not target_dim:
                errors.append(f"SEM-REF-002 Group '{g_slug}' is missing required 'field'.")
            elif str(target_dim).strip("[]") not in all_field_slugs:
                errors.append(f"SEM-REF-002 Group '{g_slug}' targets undeclared field '{target_dim}'.")


def _validate_calculation_formulas(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    all_param_slugs: Set[str],
    table_slugs: Set[str],
    errors: List[str],
) -> None:
    calcs = ds_data.get("calculations")
    if not isinstance(calcs, dict):
        return
    for c_slug, c_info in calcs.items():
        if isinstance(c_info, dict) and c_info.get("formula"):
            errors.extend(
                _validate_formula_refs(
                    str(c_info["formula"]),
                    "Calculation",
                    c_slug,
                    all_field_slugs,
                    all_param_slugs,
                    table_slugs,
                )
            )


def _validate_calculation_cycles(
    ds_data: Dict[str, Any],
    calc_slugs: Set[str],
    errors: List[str],
) -> None:
    """Detect circular references among calculations (e.g. a -> b -> a)."""
    calcs = ds_data.get("calculations")
    if not isinstance(calcs, dict) or not calc_slugs:
        return

    deps: Dict[str, List[str]] = {}
    for c_slug, c_info in calcs.items():
        if not isinstance(c_info, dict) or not c_info.get("formula"):
            continue
        refs: List[str] = []
        for qual, field_ref in extract_formula_references(str(c_info["formula"])):
            if qual and qual.lower() == "parameters":
                continue
            if field_ref in calc_slugs and field_ref not in refs:
                refs.append(field_ref)
        deps[str(c_slug)] = refs

    state: Dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=visited
    reported_cycles: Set[Tuple[str, ...]] = set()

    def dfs(node: str, path: List[str]) -> None:
        state[node] = 1
        for nxt in deps.get(node, []):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                idx = path.index(nxt)
                cycle = path[idx:] + [nxt]
                canonical = tuple(sorted(cycle[:-1]))
                if canonical not in reported_cycles:
                    reported_cycles.add(canonical)
                    errors.append(
                        f"SEM-CYC-001 Circular calculation reference detected: {' -> '.join(cycle)}."
                    )
            elif nxt_state == 0:
                dfs(nxt, path + [nxt])
        state[node] = 2

    for c_slug in deps:
        if state.get(c_slug, 0) == 0:
            dfs(c_slug, [c_slug])


def _validate_filters(
    ds_data: Dict[str, Any],
    all_field_slugs: Set[str],
    all_param_slugs: Set[str],
    table_slugs: Set[str],
    errors: List[str],
) -> None:
    _validate_filter_map(ds_data.get("filters"), all_field_slugs, all_param_slugs, table_slugs, errors)
    ext = ds_data.get("extract")
    if isinstance(ext, dict) and ext.get("filters") is not None:
        _validate_filter_map(ext.get("filters"), all_field_slugs, all_param_slugs, table_slugs, errors)


def _validate_filter_map(
    filters: Any,
    all_field_slugs: Set[str],
    all_param_slugs: Set[str],
    table_slugs: Set[str],
    errors: List[str],
) -> None:
    if not isinstance(filters, dict):
        return
    filtered_fields: Dict[str, str] = {}
    for f_slug, f_data in filters.items():
        if not SLUG_PATTERN.match(str(f_slug)):
            errors.append(
                f"SEM-ID-000 Invalid filter slug '{f_slug}': slugs must contain only letters, numbers, and underscores."
            )
        if not isinstance(f_data, dict):
            errors.append(f"Filter '{f_slug}' must be a mapping/dictionary.")
            continue
        target_f = f_data.get("field")
        if target_f:
            clean_tf = str(target_f).strip("[]")
            if clean_tf not in all_field_slugs:
                errors.append(f"SEM-FLT-002 Filter '{f_slug}' targets undeclared field '{target_f}'.")
            if clean_tf in filtered_fields:
                errors.append(
                    f"SEM-FLT-001 Duplicate filter on field '{target_f}': declared in '{filtered_fields[clean_tf]}' and '{f_slug}'."
                )
            else:
                filtered_fields[clean_tf] = f_slug
        f_formula = f_data.get("formula")
        if f_formula:
            bal_err = _check_delimiter_balance(str(f_formula))
            if bal_err:
                errors.append(f"Filter '{f_slug}' syntax error: {bal_err} in formula: {f_formula}")
            errors.extend(
                _validate_formula_refs(
                    str(f_formula), "Filter", f_slug, all_field_slugs, all_param_slugs, table_slugs
                )
            )


def validate_spec_path(target_path: str) -> Dict[str, List[str]]:
    """Validate a YAML file or directory of specs and return a mapping of file -> errors."""
    import os
    from .codec import load_yaml

    results: Dict[str, List[str]] = {}

    if os.path.isfile(target_path):
        files_to_check = [target_path]
    elif os.path.isdir(target_path):
        from .codec import load_datasource_dir

        if not os.path.exists(os.path.join(target_path, "workbook.yaml")) and not os.path.isdir(
            os.path.join(target_path, "datasources")
        ):
            try:
                merged = load_datasource_dir(target_path)
                return {target_path: validate_datasource(merged)}
            except Exception as e:
                return {target_path: [str(e)]}
        files_to_check = []
        ds_file = os.path.join(target_path, "datasource.yaml")
        if os.path.exists(ds_file):
            files_to_check.append(ds_file)

        ds_dir = os.path.join(target_path, "datasources")
        if os.path.isdir(ds_dir):
            for fname in sorted(os.listdir(ds_dir)):
                if fname.endswith(".yaml"):
                    files_to_check.append(os.path.join(ds_dir, fname))

        if not files_to_check:
            for fname in sorted(os.listdir(target_path)):
                if fname.endswith(".yaml"):
                    files_to_check.append(os.path.join(target_path, fname))
    else:
        results[target_path] = [f"Path '{target_path}' does not exist."]
        return results

    # Load sibling parameters.yaml if validating a directory with datasources/parameters.yaml
    shared_params: Dict[str, Any] = {}
    if os.path.isdir(target_path):
        p_candidates = [
            os.path.join(target_path, "datasources", "parameters.yaml"),
            os.path.join(target_path, "parameters.yaml"),
        ]
        for pc in p_candidates:
            if os.path.isfile(pc):
                try:
                    with open(pc, "r", encoding="utf-8") as pf:
                        p_doc = load_yaml(pf.read())
                        if isinstance(p_doc, dict) and isinstance(p_doc.get("parameters"), dict):
                            shared_params.update(p_doc["parameters"])
                except Exception:
                    pass

    for f_path in files_to_check:
        try:
            with open(f_path, "r", encoding="utf-8") as f:
                data = load_yaml(f.read())
            if isinstance(data, dict):
                if not data:
                    results[f_path] = ["Specification must be a non-empty mapping/dictionary."]
                else:
                    check_data = dict(data)
                    if shared_params and "models" in check_data and "parameters" not in check_data:
                        check_data["parameters"] = shared_params
                    results[f_path] = validate_datasource(check_data)
            else:
                results[f_path] = ["Specification must be a non-empty mapping/dictionary."]
        except Exception as e:
            results[f_path] = [f"Failed to parse YAML: {e}"]

    return results
