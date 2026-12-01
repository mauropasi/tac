# tac

[![CI](https://github.com/mauropasi/tac/actions/workflows/ci.yml/badge.svg)](https://github.com/mauropasi/tac/actions)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Define Tableau data sources as clean, human-readable YAML. Validate them in CI, review them in Git, and compile them into native Tableau XML deterministically.

`tac` treats YAML as the source of truth for Tableau: author connections, tables, relationships, and calculations declaratively, enforce semantic and schema rules automatically, and compile canonical `.tds` artifacts. Workbook support (`.twb`) is a work in progress on the same foundation.

---

## Why

Tableau's native XML is hostile to version control:

- **Noise**: GUIDs, ordering, and generated attributes change on every save.
- **Opacity**: calculations, relationships, and folders are buried in nested XML.
- **No review path**: a one-line formula change becomes an unreadable diff.

With `tac`, a data source is a YAML file keyed by clean slugs:

```yaml
name: snowflake_revenue_model
caption: Snowflake Revenue Model
version: "18.1"
connection:
  type: snowflake
  database: FINANCE_DB
  schema: ANALYTICS
  server: acme.snowflakecomputing.com
  warehouse: REPORTING_WH
tables:
  fct_mrr:
    model: fct_mrr
models:
  fct_mrr:
    type: source_table
    table_name: fct_monthly_recurring_revenue
    schema: ANALYTICS
columns:
  customer_id:
    data_type: string
    label: Customer ID
  arr_amount:
    data_type: real
    role: measure
    label: Annual Recurring Revenue
  mrr_amount:
    data_type: real
    role: measure
    label: Monthly Recurring Revenue
calculations:
  arr_ratio:
    formula: "SUM([arr_amount]) / SUM([mrr_amount])"
    data_type: real
    role: measure
    label: ARR to MRR Ratio
```

Changing a formula is a one-line diff:

```diff
-    formula: "SUM([arr_amount]) / SUM([mrr_amount])"
+    formula: "SUM([arr_amount]) / NULLIF(SUM([mrr_amount]), 0)"
```

---

## Installation

Requires **Python 3.10+**.

```bash
pip install tac-cli
```

Or from source:

```bash
git clone https://github.com/mauropasi/tac.git
cd tac
pip install .            # installs the `tacc` CLI with pydantic & ruamel.yaml
```

You can also run from a checkout without installing: `PYTHONPATH=src python3 -m tac --help`.

---

## Quickstart

[`examples/`](examples/README.md) is organized by workflow:
- [`examples/compile/`](examples/compile/): YAML specs to read and compile, e.g. [`sample_datasource.yaml`](examples/compile/sample_datasource.yaml) (multi-table Snowflake model with relationships, an incremental extract, LODs, sets, groups, and filters) and [`superstore.yaml`](examples/compile/superstore.yaml) (single-table retail model with formats, folders, parameters, and hierarchies).
- [`examples/decompile/`](examples/decompile/): existing Tableau files to decompile into YAML.

```bash
# 1. Validate your YAML specification (ideal for pre-commit and CI/CD gates)
tacc validate examples/compile/superstore.yaml

# 2. Compile YAML into a standalone, deterministic .tds file
tacc compile examples/compile/superstore.yaml ./output/superstore.tds

# 3. Round trip an existing .tds (no database needed)
tacc decompile examples/decompile/sample_datasource.tds ./output/spec
tacc compile ./output/spec ./output/roundtrip.tds
```

> [!NOTE]
> The example specs point to databases that don't exist on your machine, so Tableau Desktop will ask for credentials when you open the compiled `.tds`. They show what authoring looks like; the round trip in step 3 is the quickest way to try `tac` end-to-end.

> **Starting from existing `.tds` or `.tdsx` files?** You don't have to write YAML from scratch—see **[Migrating & Packaged Archives](docs/migrating.md)** to bootstrap specs with `tacc decompile` and package local `.hyper` extracts with `tacc bundle`.

---

## Validation

`tacc validate` enforces semantic and structural correctness:

- Unique, well-formed slugs and display names
- No slug collisions between physical columns and calculations
- Balanced `()`, `[]`, and `{}` (LOD) delimiters and resolved `[field]` references in formulas
- Referential integrity across relationships, hierarchies, sets, groups, and incremental extract keys
- At most one filter per field and one hierarchy per field
- Strict closed-schema validation against `pydantic` models

`tacc compile` runs semantic validation automatically and stops on errors.

---

## Commands

| Command | Description |
| :--- | :--- |
| `tacc init <name> [--single]` | Scaffold a new data source spec directory (`sources.yaml` + `semantics.yaml`, or a single `.yaml` file with `--single`). |
| `tacc validate <path>` | Validate a YAML spec file or directory (semantic rules and strict `pydantic` schema checks). |
| `tacc compile <source> <output_file>` | Compile a YAML spec (or modular spec directory) into a deterministic `.tds`. |
| `tacc decompile <source> <output_dir> [--preserve-ids] [--single]` | Bootstrap YAML specs (`sources.yaml` + `semantics.yaml`, or `datasource.yaml` with `--single`) from an existing `.tds` or `.tdsx`. |
| `tacc bundle <xml_file> <output_archive> [--assets DIR]` | Zip a compiled `.tds` and local assets (e.g. `.hyper` extracts) into a `.tdsx` archive. |
| `tacc unbundle <archive> <output_dir>` | Extract a `.tdsx` archive into raw XML and `assets/`. |

Global flags `-v` / `--verbose`, `--debug`, and `--log-file <path>` are available on all commands.

---

## Documentation

- **[Data Sources Guide](docs/datasources.md)**: Directory layout (`sources.yaml` + `semantics.yaml`), complete canonical example, and semantic validation rules.
- **[YAML Schema Reference](docs/schema/README.md)**: Browsable section-by-section field, type, default, alias, and enum reference for connections, models, tables, calculations, parameters, sets, groups, hierarchies, filters, and extracts.
- **[Migrating & Packaged Archives](docs/migrating.md)**: Avoiding cold starts with `tacc decompile`, plus working with `.tdsx` archives and local `.hyper` extracts (`tacc bundle` / `tacc unbundle`).
- **[Workbooks (WIP)](docs/workbooks.md)**: Work-in-progress `.twb` design (worksheets, dashboards, parameters).
- **[Architecture & Design](docs/architecture.md)**: Internals of the compiler, validator, XML normalizer, and determinism guarantees.

---

## Status & Roadmap

- **v0.1 — Data Sources (`.tds` / `.tdsx`)**: Supported with a 5-section semantic DSL, multi-table logical relationships, physical joins, Custom SQL, Hyper extracts, and cloud warehouse connectors (Snowflake, BigQuery, PostgreSQL, MySQL, Google Drive).
- **WIP — Workbooks (`.twb` / `.twbx`)**: Modular decomposition (`datasources/`, `worksheets/`, `dashboards/`) is in active development; typed YAML schema models for visual marks, encodings, and dashboard containers are planned for `v0.2` (see [Workbooks (WIP)](docs/workbooks.md)).

Run the test suite locally with `make test`. Licensed under the [MIT License](LICENSE).

---

*`tac` is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Tableau Software, LLC or Salesforce, Inc. Tableau is a registered trademark of Salesforce, Inc.*
