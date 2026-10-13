# tac: Tableau as Code

> Define Tableau data sources as clean, human-readable YAML. Validate them, review them in Git, and compile them into `.tds` files deterministically.

`tac` turns a Tableau data source (`.tds`) into a small set of readable, diffable YAML specs and back. Workbook support (`.twb`) is planned and will build on the same foundation.

---

## Why

Tableau's native XML is hostile to version control:

- **Noise**: GUIDs, ordering, and generated attributes change on every save.
- **Opacity**: calculations, relationships, and folders are buried in nested XML.
- **No review path**: a one-line formula change becomes an unreadable diff.

With `tac`, a data source is a YAML file keyed by clean slugs:

```yaml
name: snowflake_revenue_model
connection:
  type: snowflake
  database: FINANCE_DB
  schema: ANALYTICS
  server: acme.snowflakecomputing.com
  warehouse: REPORTING_WH
columns:
  customer_id:
    type: nominal
    role: dimension
    data_type: string
    label: Customer ID
calculations:
  arrratio:
    type: quantitative
    role: measure
    data_type: real
    label: ARR to MRR Ratio
    formula: "SUM([arr_amount]) / SUM([mrr_amount])"
```

Changing a formula is a one-line diff:

```diff
-    formula: "SUM([arr_amount]) / SUM([mrr_amount])"
+    formula: "SUM([arr_amount]) / NULLIF(SUM([mrr_amount]), 0)"
```

---

## Installation

```bash
pip install .            # from a checkout; installs the `tac` command
pip install ".[schema]"  # also installs pydantic for strict schema validation
```

No runtime dependencies are required. You can also run from a checkout without installing: `PYTHONPATH=src python3 -m tac --help`.

---

## Quickstart

```bash
# 1. Decompile a data source into YAML
tac decompile my_datasource.tds ./specs

# 2. Edit ./specs/datasource.yaml (in your editor, a PR, or a pipeline)

# 3. Validate the specs
tac validate ./specs

# 4. Compile back into a Tableau data source
tac compile ./specs ./my_datasource.tds
```

`tac compile` runs validation first and aborts on critical errors (duplicate or invalid slugs). `tac validate` reports every finding standalone, which suits CI.

### Commands

| Command | Description |
| :--- | :--- |
| `tac decompile <source> <output_dir>` | Decompile a `.tds` into modular YAML specs |
| `tac compile <source_dir> <output_file>` | Compile YAML specs into a `.tds` |
| `tac validate <path>` | Validate a spec file or directory (semantic rules, plus strict schema checks when `pydantic` is installed) |
| `tac unbundle <archive> <output_dir>` | Extract a packaged archive (`.tdsx`, `.twbx`) into XML and assets |
| `tac bundle <xml_file> <output_archive> [--assets DIR]` | Package XML and assets into an archive |
| `tac clean <source> [-o OUT]` | Strip noise (thumbnails, window state) from a `.twb` |
| `tac diff <dir_a> <dir_b>` | Compare two decompiled spec directories |

---

## Validation

`tac validate` checks, among other things:

- Unique, well-formed calculation slugs and display names
- No slug collisions between columns and calculations
- Balanced brackets and parentheses in formulas
- Hierarchies, sets, and groups referencing declared fields only
- At most one filter per field

`compile` runs these checks automatically and stops on critical errors.

---

## Python API

```python
from tac import DatasourceDecompiler, DatasourceCompiler, validate_spec_path
from tac.schema import DataSource  # typed models for the datasource spec

# Decompile
DatasourceDecompiler.from_file("my_datasource.tds").decompile("specs")

# Validate (returns {file: [errors]})
results = validate_spec_path("specs")

# Compile
xml = DatasourceCompiler("specs").compile()
with open("my_datasource.tds", "w", encoding="utf-8") as f:
    f.write(xml)
```

`tac.datasources` re-exports the datasource-focused API in one place.

---

## Status

- **v0.1**: data sources (`.tds` / `.tdsx`).
- **Planned**: workbooks, worksheets, and dashboards, built on the same schema package (`tac.schema`).

## Requirements

- Python 3.9+
- Optional: `pydantic` v2 for strict schema validation in `tac validate` (`pip install ".[schema]"`)
