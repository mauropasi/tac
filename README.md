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

## What `tac` Is Not

`tac` is built specifically to bring Tableau artifacts under version control—not to reinvent how you model data or define metrics:

- **Not a generalized "semantic layer as code"**: Although `tac` includes semantic definitions (`columns`, `calculations`, `hierarchies`, `sets`, `groups`, `filters`, `relationships`), it does not invent a universal or BI-agnostic semantic layer. It mirrors what Tableau supports today so specs compile deterministically 1:1 into native `.tds` XML.
- **Passthrough calculations only**: `tac` does not generate, transpile, or evaluate Tableau formulas from higher-level abstractions. You author standard Tableau calculation expressions; `tac` passes them through while resolving `[slug]` references and validating delimiter balance and declared fields.
- **Not a replacement for warehouse modeling**: `tac` supports complex physical joins, unions, and Custom SQL in `sources.yaml` so teams can capture and migrate what people are already doing in Tableau today. For new work, we strongly recommend modeling your data upstream in your data warehouse (for example, with **dbt**) and keeping Tableau data sources thin.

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
pip install .            # installs the `tac-cli` CLI with pydantic & ruamel.yaml
```

You can also run from a checkout without installing: `PYTHONPATH=src python3 -m tac --help`.

---

## Quickstart

[`examples/`](examples/README.md) is organized by workflow:
- [`examples/compile/`](examples/compile/): YAML specs to read and compile, e.g. [`sample_datasource.yaml`](examples/compile/sample_datasource.yaml) (multi-table Snowflake model with relationships, an incremental extract, LODs, sets, groups, and filters) and [`superstore.yaml`](examples/compile/superstore.yaml) (single-table retail model with formats, folders, parameters, and hierarchies).
- [`examples/decompile/`](examples/decompile/): existing Tableau files to decompile into YAML.

```bash
# 1. Validate your YAML specification (ideal for pre-commit and CI/CD gates)
tac-cli validate examples/compile/superstore.yaml

# 2. Compile YAML into a standalone, deterministic .tds file
tac-cli compile examples/compile/superstore.yaml ./output/superstore.tds

# 3. Round trip an existing .tds (no database needed)
tac-cli decompile examples/decompile/sample_datasource.tds ./output/spec
tac-cli compile ./output/spec ./output/roundtrip.tds
```

> [!NOTE]
> The example specs point to databases that don't exist on your machine, so Tableau Desktop will ask for credentials when you open the compiled `.tds`. They show what authoring looks like; the round trip in step 3 is the quickest way to try `tac` end-to-end.

> **Starting from existing `.tds` or `.tdsx` files?** You don't have to write YAML from scratch—see **[Migrating & Packaged Archives](docs/migrating.md)** to bootstrap specs with `tac-cli decompile` and package local `.hyper` extracts with `tac-cli bundle`.

---

## Validation

`tac-cli validate` enforces semantic and structural correctness:

- Unique, well-formed slugs and display names
- No slug collisions between physical columns and calculations
- Balanced `()`, `[]`, and `{}` (LOD) delimiters and resolved `[field]` references in formulas
- Referential integrity across relationships, hierarchies, sets, groups, and incremental extract keys
- At most one filter per field and one hierarchy per field
- Strict closed-schema validation against `pydantic` models

`tac-cli compile` runs semantic validation automatically and stops on errors.

---

## Commands

| Command | Description |
| :--- | :--- |
| `tac-cli init <name> [--single]` | Scaffold a new data source spec directory (`sources.yaml` + `semantics.yaml`, or a single `.yaml` file with `--single`). |
| `tac-cli validate <path>` | Validate a YAML spec file or directory (semantic rules and strict `pydantic` schema checks). |
| `tac-cli compile <source> <output_file>` | Compile a YAML spec (or modular spec directory) into a deterministic `.tds`. |
| `tac-cli decompile <source> <output_dir> [--preserve-ids] [--single]` | Bootstrap YAML specs (`sources.yaml` + `semantics.yaml`, or `datasource.yaml` with `--single`) from an existing `.tds` or `.tdsx`. |
| `tac-cli bundle <xml_file> <output_archive> [--assets DIR]` | Zip a compiled `.tds` and local assets (e.g. `.hyper` extracts) into a `.tdsx` archive. |
| `tac-cli unbundle <archive> <output_dir>` | Extract a `.tdsx` archive into raw XML and `assets/`. |

Global flags `-v` / `--verbose`, `--debug`, and `--log-file <path>` are available on all commands.

---

## CI/CD & GitOps Model

`tac` is intentionally **stateless and offline**—it validates YAML specs and compiles deterministic `.tds` build artifacts, leaving server deployment to your CI/CD pipeline:

- **On Pull Requests**: run `tac-cli validate <path>` as a fast, credential-free CI gate.
- **On Merge to `main`**: run `tac-cli compile <source> dist/model.tds` and publish the artifact using your own deployment step (`tabcmd publish --overwrite` or `tableauserverclient` with `Overwrite`), routing to the target `(Site, Project)` via your CI environment config.
- **Credentials & Secrets**: `.tds` files do not store database passwords or OAuth tokens, and `tac` never handles server credentials—managing Tableau Server/Cloud tokens and embedding/injecting database credentials at publish time is the deployment step's responsibility.
- **Preventing ClickOps Drift**: `tac` does not maintain a remote state file. Lock down CI-managed Projects in Tableau Server/Cloud so analysts have **Connect / View** permissions and only the CI service account has **Save / Overwrite** permissions. If an emergency manual edit ever happens on the server, download the `.tds` and run `tac-cli decompile` on a branch to inspect the diff against `main`.

---

## Documentation

- **[Data Sources Guide](docs/datasources.md)**: Directory layout (`sources.yaml` + `semantics.yaml`), complete canonical example, and semantic validation rules.
- **[YAML Schema Reference](docs/schema/README.md)**: Browsable section-by-section field, type, default, alias, and enum reference for connections, models, tables, calculations, parameters, sets, groups, hierarchies, filters, and extracts.
- **[Migrating & Packaged Archives](docs/migrating.md)**: Avoiding cold starts with `tac-cli decompile`, plus working with `.tdsx` archives and local `.hyper` extracts (`tac-cli bundle` / `tac-cli unbundle`).
- **[Workbooks (WIP)](docs/workbooks.md)**: Work-in-progress `.twb` design (worksheets, dashboards, parameters).
- **[Architecture & Design](docs/architecture.md)**: Internals of the compiler, validator, XML normalizer, and determinism guarantees.

---

## Status & Roadmap

- **v0.1 — Data Sources (`.tds` / `.tdsx`)**: Supported with a declarative YAML DSL split into two layers:
  - **Sources**: Connections (Snowflake, BigQuery, PostgreSQL, MySQL, Google Drive), physical models (tables, joins, unions, Custom SQL), and Hyper extracts.
  - **Semantics**: Logical tables, multi-table relationships, columns, calculations, parameters, sets, groups, hierarchies, and filters.
- **WIP — Workbooks (`.twb` / `.twbx`)**: Modular decomposition (`datasources/`, `worksheets/`, `dashboards/`) is in active development; typed YAML schema models for visual marks, encodings, and dashboard containers are planned for `v0.2` (see [Workbooks (WIP)](docs/workbooks.md)).
- **Planned (`v0.2+`) — Project Scope & `manifest.json`**:
  - Multi-asset workspaces via `tac_project.yml` (shared connections, `dev`/`prod` environments, field presets, and asset metadata such as `owner` and `tags`), keeping single-file mode 100% backward compatible.
  - Project-wide `build` with `--select` selectors and a compiled `target/manifest.json` IR artifact to power cross-asset lineage and breaking-change checks, semantic `diff` PR summaries, slim CI publishing (`state:modified+`), and static documentation.
- **Planned (`v0.2+`) — `dbt` & Data Catalog Integrations**:
  - **Upstream contract checks (`dbt` → `tac`)**: Optional `--dbt-manifest` validation to verify that physical tables, schemas, and columns referenced in `tac` specs exist in compiled `dbt` models before a BI PR merges.
  - **Downstream lineage export (`tac` → `dbt` / Catalogs)**: Export resolved project IR and metadata into `dbt` `exposures.yml` (mapping datasources and workbooks back to upstream models) and extensible adapters for data catalogs (such as DataHub, OpenMetadata, or Alation) while keeping `tac` core stateless.

Run the test suite locally with `make test`. Licensed under the [MIT License](LICENSE).

---

*`tac` is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Tableau Software, LLC or Salesforce, Inc. Tableau is a registered trademark of Salesforce, Inc.*
