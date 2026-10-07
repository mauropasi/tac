# Tableau BI-as-Code: Capabilities, Provenance & Desktop Verification Matrix

> **Core Principle**: All test files must come from authentic **Tableau Public** downloads or authentic **Tableau Desktop** exports. No files are generated synthetically out of thin air.
> 
> If any authentic file is adjusted or transformed to isolate a specific test case, a **`README.md` must be placed right next to the file** documenting:
> 1. The original Tableau Public source URL and author.
> 2. The exact edits performed (e.g. which calculation, shelf, or layout setting was modified).
> 3. The rationale for the adjustment.

---

## Progress Overview

| Category | Total Capabilities | Verified | In Progress | Pending Download |
| :--- | :---: | :---: | :---: | :---: |
| **CAT-01: Data Source & Connectivity** | 8 | 0 | 0 | 8 |
| **CAT-02: Modeling & Calculations** | 6 | 0 | 0 | 6 |
| **CAT-03: Worksheets & Visuals** | 7 | 0 | 0 | 7 |
| **CAT-04: Dashboards & Layouts** | 6 | 0 | 0 | 6 |
| **CAT-05: Packaging & Assets** | 4 | 0 | 0 | 4 |
| **Total** | **31** | **0** | **0** | **31** |

---

## Provenance & Verification Legend

| Tag | Meaning |
| :--- | :--- |
| **`Tableau-Public`** | Downloaded directly from Tableau Public (link documented in folder `README.md`). |
| **`Human-Desktop`** | Authored or exported directly by you using Tableau Desktop GUI. |
| **`Adapted-Public`** | Downloaded from Tableau Public and adjusted to isolate a feature (documented in folder `README.md`). |
| 🟢 **`Engine: PASS`** | Automated round-trip unpack/pack verification passed with 100% YAML idempotence. |
| ⏳ **`Desktop: Pending`** | Awaiting verification in Tableau Desktop by human user. |
| ✅ **`Desktop: Verified`** | Verified in Tableau Desktop by human user (no errors, visual layout intact). |

---

## Category 1: Data Sources & Connectivity (`CAT-01`)

| ID | Capability | Target Folder | Expected File Type | Source / Provenance | Engine Status | Desktop Verified |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **`CAT-01-01`** | Local Flatfile (Excel / CSV) | `catalog/capabilities/CAT-01-DATASOURCES/01-local-flatfile` | `.tds` / `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-01-02`** | Custom SQL with Parameters | `catalog/capabilities/CAT-01-DATASOURCES/02-custom-sql-with-param` | `.tds` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-01-03`** | Multi-Table Physical Joins | `catalog/capabilities/CAT-01-DATASOURCES/03-multi-table-physical-joins` | `.tds` / `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-01-04`** | Modern Logical "Noodle" (2020.2+) | `catalog/capabilities/CAT-01-DATASOURCES/04-logical-noodle-relationships` | `.tds` / `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-01-05`** | Table Unions | `catalog/capabilities/CAT-01-DATASOURCES/05-unions` | `.tds` / `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-01-06`** | Published Datasource Stub (`sqlproxy`) | `catalog/capabilities/CAT-01-DATASOURCES/06-published-sqlproxy` | `.tds` / `.twb` | ⏳ Pending Desktop Export | ⚪ Pending | ⏳ Pending |
| **`CAT-01-07`** | Cloud Warehouse (Snowflake/Postgres) | `catalog/capabilities/CAT-01-DATASOURCES/07-cloud-warehouse` | `.tds` | ⏳ Pending Desktop Export | ⚪ Pending | ⏳ Pending |
| **`CAT-01-08`** | Extract Definitions & Filters | `catalog/capabilities/CAT-01-DATASOURCES/08-extract-definition` | `.tds` / `.tdsx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |

---

## Category 2: Modeling & Calculations (`CAT-02`)

| ID | Capability | Target Folder | Expected File Type | Source / Provenance | Engine Status | Desktop Verified |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **`CAT-02-01`** | Level of Detail (LODs) | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/01-lod-expressions` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-02-02`** | Table Calculations | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/02-table-calculations` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-02-03`** | Dynamic Parameters | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/03-parameters-dynamic` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-02-04`** | Sets and Groups | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/04-sets-and-groups` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-02-05`** | Bins and Drilldown Hierarchies | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/05-bins-and-hierarchies` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-02-06`** | Formatting & Aliases | `catalog/capabilities/CAT-02-MODELING-CALCULATIONS/06-aliases-and-formatting` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |

---

## Category 3: Worksheets & Visuals (`CAT-03`)

| ID | Capability | Target Folder | Expected File Type | Source / Provenance | Engine Status | Desktop Verified |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **`CAT-03-01`** | Dual-Axis Charts (Synchronized) | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/01-dual-axis-synchronized` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-02`** | Multiple Marks Cards | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/02-multi-mark-cards` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-03`** | Geospatial & Map Layers | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/03-geospatial-map-layers` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-04`** | Specialty Marks (Shape, Area, Pie) | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/04-specialty-marks` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-05`** | Reference Lines & Bands | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/05-reference-lines-bands` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-06`** | Viz-in-Tooltip | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/06-viz-in-tooltip` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-03-07`** | Complex Filters (Top N, Relative Date) | `catalog/capabilities/CAT-03-WORKSHEETS-VISUALS/07-complex-filters` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |

---

## Category 4: Dashboards & Layouts (`CAT-04`)

| ID | Capability | Target Folder | Expected File Type | Source / Provenance | Engine Status | Desktop Verified |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **`CAT-04-01`** | Strict Nested Layout Containers | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/01-nested-containers` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-04-02`** | Floating Containers & Z-Ordering | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/02-floating-objects` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-04-03`** | Dynamic Zone Visibility (DZV) | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/03-dynamic-zone-visibility` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-04-04`** | Device Designer (Phone / Tablet) | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/04-device-layouts` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-04-05`** | Dashboard Actions | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/05-dashboard-actions` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-04-06`** | Interactive Dashboard Widgets | `catalog/capabilities/CAT-04-DASHBOARDS-LAYOUT/06-interactive-widgets` | `.twbx` / `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |

---

## Category 5: Packaging & Assets (`CAT-05`)

| ID | Capability | Target Folder | Expected File Type | Source / Provenance | Engine Status | Desktop Verified |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| **`CAT-05-01`** | Packaged Workbook with Hyper (`.twbx`) | `catalog/capabilities/CAT-05-PACKAGING-ASSETS/01-twbx-hyper-extract` | `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-05-02`** | Custom Shapes & Images (`.twbx`) | `catalog/capabilities/CAT-05-PACKAGING-ASSETS/02-twbx-custom-shapes-images` | `.twbx` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
| **`CAT-05-03`** | Preferences & Color Palettes | `catalog/capabilities/CAT-05-PACKAGING-ASSETS/03-preferences-color-palettes` | `.twb` | ⏳ Pending Desktop Export | ⚪ Pending | ⏳ Pending |
| **`CAT-05-04`** | Format Change Manifest Flags | `catalog/capabilities/CAT-05-PACKAGING-ASSETS/04-change-manifest-feature-flags` | `.twb` | ⏳ Pending Download | ⚪ Pending | ⏳ Pending |
