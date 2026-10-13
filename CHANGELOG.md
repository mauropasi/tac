# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0]

First release, focused on Tableau data sources (`.tds` / `.tdsx`).

### Added
- `tac decompile`: turn a `.tds` into modular, diffable YAML specs.
- `tac compile`: compile YAML specs into a deterministic `.tds`.
- `tac validate`: standalone semantic validation (slug uniqueness, field references, formula balance, one filter per field), plus strict schema checks when `pydantic` is installed. `compile` runs the same validation and aborts on critical errors.
- `tac.schema`: typed datasource schema (`DataSource`, `Column`, `Calculation`, `Parameter`, `Hierarchy`, `Set`, `Group`, filters, connection, extract, and data model types).
- `tac.datasources`: datasource-focused API (`DatasourceCompiler`, `DatasourceDecompiler`).
- `tac bundle` / `tac unbundle`: package and extract `.tdsx` / `.twbx` archives.
- `tac clean` and `tac diff` utilities.
- `python -m tac` entry point and a `tac` console script.

### Notes
- Workbook (`.twb`) round-tripping works internally but has no schema yet and is not part of the supported surface. Planned for a later release.
