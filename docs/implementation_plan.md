# Implementation Plan: Real-World Tableau BI-as-Code Engine (`tabpack`)

## 1. Context & Motivation

A toy prototype on hand-crafted XML validates the core concept, but real-world Tableau workbooks and datasources are notoriously complex:
- **Logical vs. Physical Data Models**: Multi-table relationships ("noodles"), join trees, unions, custom SQL queries, and column mappings.
- **Complex Analytics Features**: Level of Detail (LOD) expressions, table calculations, sets, groups, bins, combined fields, parameters with dynamic list domains.
- **Rich Dashboard Layouts**: Nested tiled and floating containers, device-specific layouts (Desktop, Tablet, Phone), dynamic zone visibility (`_.fcp.DynamicZoneVisibility`), formatted rich-text XML runs.
- **Packaged Workbooks (`.twbx`)**: ZIP archives bundling `.twb` XML, `.hyper` data extracts, custom shapes, and images.
- **Datasource Architectures**: Embedded vs. Published (`sqlproxy`), flat files (Excel/CSV/Hyper) vs. warehouse connections (Snowflake/PostgreSQL/BigQuery).

To turn this into a production-grade BI-as-Code solution, we need a rigorous, test-driven approach tested against a diverse catalog of real-world workbooks and datasources.

---

## 2. Phased Roadmap

```mermaid
flowchart TD
    P1["Phase 1: Test Catalog Acquisition & Synthesis"] --> P2["Phase 2: Schema Profiling & Edge-Case Discovery"]
    P2 --> P3["Phase 3: Lossless Architecture & Engine Hardening"]
    P3 --> P4["Phase 4: Round-Trip Testing Harness & Diff Auditing"]
    P4 --> P5["Phase 5: BI-as-Code Editing & Artifact Generation"]
```

---

### Phase 1: Test Catalog Acquisition & Synthesis

**Objective**: Assemble a rich, standardized corpus of real-world Tableau workbooks and datasources representing diverse versions, chart types, modeling techniques, and industries.

#### 1.1 Workbook Catalog (20 Diverse Real-World Workbooks)
Source 20 representative workbooks from Tableau Public (top-voted, "Viz of the Day", and Tableau standard template workbooks) covering:
1. **Classic Superstore & Regional Sales**: Standard metrics, hierarchies, dual-axis charts.
2. **Executive Multi-KPI Dashboard**: Nested vertical/horizontal containers, KPI scorecards, date filters.
3. **Advanced Visualizations**: Scatter plots with trend lines, Sankey diagrams, radar charts, jitter plots, heatmaps.
4. **Geospatial & Mapping**: Map layers, custom geographic roles, polygon/shape spatial files.
5. **Device Designer Layouts**: Dashboards with dedicated Phone and Tablet variations.
6. **LOD & Table Calculations**: Fixed/Include/Exclude LODs, Window functions, running totals.
7. **Dynamic Zone Visibility**: Show/hide containers controlled by parameter toggles.
8. **Multi-Table Logical Models**: Multi-table relationships (Tableau 2020.2+ noodles) rather than single flat tables.

#### 1.2 Datasource Catalog (Diverse Connectivity & Modeling)
Create a dedicated `catalog/datasources/` matrix with:
1. **Local Flat Files**: CSV, Excel (`.xlsx`), and local Hyper extracts (`.hyper`).
2. **Custom SQL Data Sources**: Subqueries, parameters inside SQL (`<relation type='text'>`).
3. **Multi-Table Relational (Joins & Unions)**: Physical table joins (`inner`, `left`, `full`) and unions.
4. **Multi-Table Relationships (Logical Layer / Noodles)**: Separate logical tables connected via relationship clauses (`<relation type='project'>`).
5. **Standalone `.tds` and `.tdsx` files**: Exported from real workbooks.
6. **Published Datasource Stubs (`sqlproxy`)**: Datasources configured to connect to Tableau Server/Cloud hosted datasources over HTTPS.
7. **Local Warehouse Prototypes**: DuckDB / SQLite / mock PostgreSQL connection definitions.

---

### Phase 2: Schema Profiling & Edge-Case Discovery

**Objective**: Automatically inspect and catalog every XML node, attribute, and feature in our test catalog to map edge cases.

#### Tasks:
1. **Build a Catalog Scanner (`profiler.py`)**:
   - Parse all catalog workbooks and datasources with `ElementTree`.
   - Inventory all unique XML tags, attributes, and namespace occurrences.
   - Generate a feature-support matrix:
     - Number of data sources, relations, joins, calculations, LODs.
     - Worksheets, shelf expressions, mark types, encodings.
     - Dashboard containers, device layouts, dynamic visibility flags.
2. **Catalog Gap Analysis Report**:
   - Compare discovered elements against the official Tableau XSD schemas (`tableau-document-schemas`).
   - Identify which elements are semantic (must be translated to clean YAML) vs. presentation/boilerplates (which must be preserved in lossless metadata).

---

### Phase 3: Lossless Architecture & Engine Hardening

**Objective**: Replace naive parsing with a **Lossless Canonical Intermediate Representation (IR)** and support both `.twb` and `.twbx`.

#### Key Architecture Enhancements:
1. **`.twbx` and `.tdsx` Archive Handling**:
   - Extract ZIP archives preserving data extracts (`Data/*.hyper`), custom shapes (`Shapes/`), and images.
   - Re-pack into valid ZIP format matching Tableau Desktop archive expectations.
2. **Lossless Semantic Decomposition**:
   - **Semantic Extraction**: Formulas, columns, parameters, marks, shelves, and layout trees are extracted into clean, human-readable YAML for easy Git diffing.
   - **Lossless Passthrough (`_raw`)**: Complex styling, fonts, color palettes, and vendor flags are preserved verbatim in deterministic sub-sections so no presentation details are lost on re-pack.
3. **Multi-Table Relational & Logical Model Support**:
   - Support both legacy physical joins and modern logical noodle relationships.
4. **Dashboard Layout Normalization**:
   - Hierarchical container representations that stabilize zone IDs across edits to prevent renumbering diff churn.
   - Device layout support (Desktop vs Tablet vs Phone).

---

### Phase 4: Round-Trip Testing Harness & Diff Auditing

**Objective**: Verify with mathematical certainty that unpacking and re-packing any workbook in the catalog causes zero functional degradation and zero unintended diff noise.

#### Testing Protocol:
1. **Cycle 1**: Raw `.twb` $\rightarrow$ Unpack $\rightarrow$ Directory A
2. **Cycle 2**: Directory A $\rightarrow$ Pack $\rightarrow$ Packed `.twb`
3. **Cycle 3**: Packed `.twb` $\rightarrow$ Unpack $\rightarrow$ Directory B
4. **Verification Checks**:
   - **Idempotence**: `Directory A == Directory B` (100% byte-for-byte identical YAML files).
   - **Functional Invariance**: Packed `.twb` has identical tables, columns, formulas, shelves, marks, and zone hierarchies.
   - **Git Diff Benchmark**: Compute git diff size before vs. after cleaning/unpacking across all 20 workbooks.

---

### Phase 5: BI-as-Code Editing Workflows & Usability Experiments

**Objective**: Test what it actually feels like to develop "Headless Tableau" by editing YAML files and inspecting the generated workbooks.

#### Hands-On Experiments:
1. **Calculation Refactoring**:
   - Edit calculated field formulas in YAML (e.g., adding edge-case handling, LOD adjustments).
   - Re-pack and verify the calculation compiles properly.
2. **Datasource Decoupling**:
   - Convert a workbook from an embedded local datasource to a standalone datasource or simulate a published datasource connection (`sqlproxy`).
3. **Headless Dashboard Modification**:
   - Reorder dashboard zones or swap a worksheet in a layout container via YAML.
4. **Upstream Metric Propagation Simulation**:
   - Script a workflow where a simulated dbt model change (e.g. newly added metric column) updates the datasource YAML and generates a validated `.twb` ready for deployment.
5. **Git PR Review Simulation**:
   - Create a realistic pull request diff showing how a reviewer reviews a business logic change in GitHub vs. raw XML.
