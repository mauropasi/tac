# Tableau as Code (`tac`) — v0.1 Shipping Manifest & Surface Policy

> **Non-negotiable Principle**: Only code and assets required to install, use, validate, and test `tac` shall be shipped in the release branch and distributable package. All internal research scripts, scraping tools, local absolute file paths, and dead optional dependencies must be excised.

---

## 1. Shipping Surface Boundary

### What Belongs in the Shippable Release (`release/v0.1` and PyPI package)
* `src/tac/` — Core library and CLI:
  * `cli.py` — Console entry points (`tac compile`, `tac decompile`, `tac validate`, `tac bundle`, `tac unbundle`, `tac clean`, `tac diff`).
  * `compiler/` — Canonical Tableau XML synthesis (modern Object Model).
  * `decompiler/` — XML to clean declarative YAML converter.
  * `schema/` — Typed Pydantic data models for data sources, columns, calculations, and relationships.
  * `datasources/` — High-level programmatic API for data practitioners.
  * `validator.py` — Semantic and referential integrity validator.
  * `archive_helper.py` — Archive packaging (.tdsx, .twbx).
  * `xml_codec.py`, `yaml_codec.py`, `naming.py`, `logger.py`, `xml_normalizer.py`.
* `tests/` — Test suite runnable with zero dependencies via `python3 -m unittest discover tests`.
* `examples/` — Clean, modern, 100% Tableau Desktop 2026.2 XSD schema-validated examples:
  * `superstore.yaml`, `superstore.tds`, `superstore.tdsx`
  * `sample_datasource.yaml`, `sample_datasource.tds`
  * `sample_superstore.twb`
  * `unpacked_datasource/`, `unpacked_superstore/`
* `docs/` — Public architectural, format, and semantic specifications (`yaml_specification_schema.md`, `SEMANTIC_SPECIFICATION.md`, `architecture_and_design.md`, `SHIPPING_MANIFEST.md`). Internal project history, market analyses, and ADR records are isolated in `docs/project/`.
* `pyproject.toml` — Modern PEP 517/621 packaging metadata (strictly scoped, no dead dependencies).
* `LICENSE` — Standard MIT open-source license.
* `README.md` — User documentation with CI, Python version, and License badges.
* `CHANGELOG.md` — Semantic version release notes.
* `.github/workflows/ci.yml` — Automated GitHub Actions CI pipeline testing Python 3.10, 3.11, and 3.12.
* `.pre-commit-hooks.yaml` — Git pre-commit hook definition for `tac validate`.

---

## 2. Excluded Internal & R&D Scaffolding

The following components were used strictly for exploratory reverse-engineering, catalog scraping, and local benchmarking. They must **never** be included in the release branch:

| Excluded Component | Rationale |
| :--- | :--- |
| `scripts/batch_download_candidates.py` | Tableau Public scraper (requires internal catalog) |
| `scripts/catalog_ingest.py` | Ingests downloaded workbooks into catalog database |
| `scripts/discover_candidates.py` | Scraping discovery for Tableau Public API |
| `scripts/download_tableau_public.py` | Tableau Public web downloader |
| `scripts/manage_tableau_public.py` | Headless browser management for downloads |
| `scripts/map_all_downloaded.py` | Local mapping tool for downloaded `.twbx` files |
| `scripts/profile_catalog.py` | Catalog metadata profiling script |
| `scripts/semantic_twb_diff.py` | Internal legacy diff tool |
| `scripts/upload_to_tableau.py` | Experimental cloud upload script (relies on credentials) |
| `scripts/verify_capabilities.py` | Local capabilities verification (points to local `catalog/`) |
| `scripts/run_capabilities.py` | Local capabilities harness (points to local `catalog/`) |
| `scripts/test_in_tableau.py` | Local GUI test runner invoking macOS Tableau Desktop via LaunchServices |
| `catalog/` | 500+ MB of downloaded Tableau Public `.twbx` archives and local runs |
| `external/` | Vendor schemas repository checkout |
| `tableau_cloud.yaml` / `tableau_cloud.example.yaml` | Cloud credential experiments |

---

## 3. Hygiene & Consistency Rules

1. **Zero Personal Machine Paths**: No file in `docs/`, `src/`, or `examples/` may contain `/Users/agy/...` or machine-specific absolute URIs.
2. **Consistent Project Naming**: The project is **Tableau as Code (`tac`)**. All obsolete prototype names (`tabpack`, `tableau_unpacker`) must be replaced.
3. **Aligned Python Version Requirement**: Both `pyproject.toml` and `README.md` must strictly mandate `Python >= 3.10`.
4. **Zero Dead Dependencies**: `pyproject.toml` must remove unused `cloud = ["tableauserverclient...", ...]` extras. `tac` runtime core requires 0 dependencies. Optional schema validation is `[schema]` (`pydantic>=2`). Optional formatting is `[yaml]` (`ruamel.yaml>=0.17`).
