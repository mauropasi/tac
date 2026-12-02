# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- Promoted `pydantic>=2` and `ruamel.yaml>=0.17` to required runtime dependencies and removed the custom fallback YAML parser and stdlib schema shim.

## [0.1.0]

First release, focused on Tableau data sources (`.tds` / `.tdsx`).

### Added
- `tac-cli init`: scaffold a new data source specification directory (`sources.yaml` + `semantics.yaml`) or single-file spec (`--single`).
- `tac-cli validate`: standalone semantic validation (slug uniqueness, field references, formula delimiter balance, one filter per field), plus strict closed-schema checks (`pydantic` when installed, or built-in zero-dependency strict validator).
- `tac-cli compile`: compile YAML datasource specs (single file or modular directory) into deterministic `.tds` XML (running semantic validation first).
- Declarative YAML Data Source DSL: multi-connection and single-connection definitions (`connections:` / `connection:`), composable physical `models:` (`source_table`, `custom_sql`, `inner_join`, `left_join`, `right_join`, `full_join`, `union`), logical `tables:` and `relationships:`, flat slug-keyed `columns:` (with `table:` attribute for multi-table models), `calculations:` (including LODs and bins), `parameters:`, `hierarchies:`, `sets:`, `groups:`, `filters:`, and Hyper `extract:` configuration.
- `tac-cli decompile`: bootstrap clean, diffable YAML specs (`sources.yaml` + `semantics.yaml` by default, or `datasource.yaml` with `--single`) from existing `.tds` or `.tdsx` files (`--preserve-ids` for downstream workbook compatibility).
- `tac-cli bundle` / `tac-cli unbundle`: ZIP helpers for packaging and extracting `.tdsx` archives with local assets.
- `python -m tac` entry point and `tac` console script.

### Notes
- Workbook (`.twb`) compilation/decompilation is a work in progress (`docs/workbooks.md`) and is not yet part of the supported schema surface.
