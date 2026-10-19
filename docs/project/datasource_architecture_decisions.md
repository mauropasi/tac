# Architecture Decision Record: Tableau as Code (TaC) Datasource Specification

**Status**: Accepted  
**Date**: 2026-10-08  
**Scope**: Datasource deconstruction, specification schema, and compiler reconstruction (`.tds` / `.tdsx` / `.twb`)

---

## 1. Context & Motivation

In the initial implementation of `tableau_unpacker`, workbooks and datasources were deconstructed via 1:1 XML Abstract Syntax Tree (AST) translation into YAML. While this proved round-trip idempotence and Tableau 2026 XSD schema compliance across all 28 capability suites, the resulting YAML for real-world datasources was bloated and unmaintainable:

* A single flatfile datasource ([`kpis.yaml`](file:///Users/agy/Documents/github/coding_projects/tableau_unpacker/catalog/capabilities/CAT-01-DATASOURCES/01-local-flatfile/tac/spec/datasources/kpis.yaml)) spanned **3,648 lines**.
* **~48% (~1,735 lines)** consisted of machine-generated `<metadata-records>` describing physical schema descriptors (`remote-type`, `local-type`, `ordinal`, `collation`, `contains-null`).
* **~11% (394 lines)** consisted of nested XML AST trees for `folder-item` elements.
* **~6% (210 lines)** consisted of derivative `<column-instance>` tags.
* Calculated fields exposed raw internal 16-digit timestamp IDs (`[Calculation_0630328133642503]`) across definitions and cross-formula references.

To establish a true **Tableau as Code (TaC)** semantic layer that is intuitive for both human analytics engineers and LLMs, we reviewed generative patterns from `cwtwb` and modern analytics engineering practices (e.g. dbt, LookML), adopting a modular, human-readable, and deterministic architecture.

---

## 2. Key Decisions

### Decision 1: Stable, Deterministic Slugs & Internal ID Convention
* **Internal ID Convention**: Calculations compile to `[Calculation_{slug}]`, matching Tableau Desktop's expected `[Calculation_` prefix while replacing random integers with semantic, stable slugs.
* **Three-Layer Identity**:
  1. **Logical Code Key (Slug)**: Immutable developer-facing identifier in YAML (e.g. `profit_ratio`, `mr_1_moving_range`).
  2. **Display Name (`name` / `caption`)**: Mutable human label shown on Tableau shelves and chart cards (e.g. `"Operating Margin %"`). Can be renamed anytime without breaking downstream workbooks.
  3. **Compiled Tableau Name (`id`)**: The XML attribute `name='[Calculation_{slug}]'`.
* **Idempotent Overwrite on Tableau Server**: Downstream workbooks on Tableau Server resolve published datasource fields by the internal `name` attribute, **not** the caption. By keeping `[Calculation_{slug}]` stable, overwriting a published datasource (`.tds`) on Tableau Server is **100% non-breaking** for existing production workbooks.
* **Adopting Legacy Datasources**: Existing production IDs can be preserved via an explicit `id:` attribute (e.g. `id: "[Calculation_0630328133642503]"`). When `[Calculation_{slug}]` is the name, `id:` is omitted cleanly.
* **Reserved System Identifiers**: Standard out-of-the-box system fields (`[Number of Records]`, `[Measure Names]`, `[Measure Values]`, auto-generated table counts) are preserved as-is and never converted to `Calculation_*`.

---

### Decision 2: Modular 4-File Datasource Layout
Instead of dumping thousands of lines into a monolithic `kpis.yaml`, each datasource is represented as a modular directory:

```text
datasources/<datasource_slug>/
  ├── datasource.yaml        # Connection, physical table/query, & extract settings (~15 lines)
  ├── archetypes.yaml        # Reusable data types & formatting presets (~30 lines)
  ├── columns.yaml           # Physical database column overrides (~15 lines)
  └── calculations.yaml      # Business logic formulas (~80 lines)
```

*(The compiler remains dual-compatible, supporting both modular directories and legacy single-file YAMLs).*

---

### Decision 3: Archetypes Focused Exclusively on Types & Formats (with Inheritance)
To maintain strict separation of concerns, **Archetypes describe what the data is, not where it lives in the UI**:
* Archetypes define: `datatype`, `role`, `type`, `aggregation`, `default_format`, and `semantic_role`.
* Archetypes **do not** define folders. This allows archetypes like `currency` or `percentage` to be reused across different folders without conflict.
* **CSS-Style Inheritance (`extends`)**: Archetypes can inherit and specialize from base archetypes:

```yaml
# archetypes.yaml
archetypes:
  measure:
    role: measure
    type: quantitative
    datatype: real
    aggregation: Sum

  currency:
    extends: measure
    default_format: "$#,##0"

  currency_cents:
    extends: currency
    default_format: "$#,##0.00"

  percentage:
    extends: measure
    default_format: "0.0%"

  categorical:
    role: dimension
    type: nominal
    datatype: string

  geo_zip:
    extends: categorical
    semantic_role: "[ZipCode].[Name]"
```

---

### Decision 4: Intent-Explicit Hierarchy (Addressing the Terraform Critique)
A major critique of complex configuration languages (like Terraform) is that heavy indirection and hidden inheritance make it difficult to understand the **semantic intent and blast radius** without running a compiler or diff tool.

To make intent immediately visible at a glance without compilation:
1. Both `calculations.yaml` and `columns.yaml` follow an explicit 2-level hierarchy:
   $$\text{Role } (\text{measures} \;/\; \text{dimensions}) \;\longrightarrow\; \text{Folder } (\text{"Folder Name"} \;/\; \text{\_default}) \;\longrightarrow\; \text{Fields}$$
2. An engineer reviewing a PR immediately sees:
   * **Origin**: Calculated field vs. Physical database column (by file).
   * **Analytical Role**: Measure (green pill) vs. Dimension (blue pill).
   * **UI Placement**: Target Tableau navigation folder.
   * **Business Logic**: Formula or remote database mapping.
3. Explicit overrides are always supported: setting `role: dimension` explicitly overrides any inherited archetype default.

```yaml
# calculations.yaml
measures:
  "Statistical Process Control":
    1_beginning_variable:
      type: spc_decimal
      name: "1.Beginning Variable"
      formula: "AVG([Actual])"

  _default:
    number_of_records:
      type: measure
      name: "Number of Records"
      id: "[Number of Records]"
      datatype: integer
      formula: "1"

dimensions:
  "Statistical Process Control":
    spc_trend_color:
      type: categorical
      name: "SPC Trend Color"
      formula: 'IF [3_spc_variable] > [spc_ucl] THEN "Red" ELSE "Green" END'
```

---

### Decision 5: Clean Slugs for Database Columns (`remote_name`)
In `columns.yaml`, awkward bracketed keys (e.g. `"[75%ile]":` or `"[Postal Code]":`) are eliminated in favor of clean snake_case slugs paired with a `remote_name:` attribute:

```yaml
# columns.yaml
measures:
  "KPI Benchmarks":
    target:
      remote_name: "75%ile"       # Physical column in database/hyper extract
      name: "Target"              # Display label in Tableau
      hidden: true                # Hidden from end-user field picker

dimensions:
  "Demographics":
    zip_code:
      remote_name: "Postal Code"
      type: geo_zip
      name: "ZIP Code"

    state:
      remote_name: "State"        # If remote_name matches slug title, it can be omitted
      type: categorical
```

**Benefits**:
* Consistent snake_case keys across both `calculations.yaml` and `columns.yaml`.
* Formulas can cleanly reference `[target]` without escaping special characters.
* Clear distinction between the **Code Key** (`target`), the **Physical Column** (`75%ile`), and the **Display Caption** (`Target`).

---

### Decision 6: Dynamic Compiler Synthesis (Zero Boilerplate)
The reconstructor (`TableauPacker`) synthesizes verbose XML elements on the fly:
1. **Metadata Records**: The compiler introspects physical schema files (`.hyper`, `.csv`, `.xlsx`) or cached schemas, auto-generating the 800+ lines of `<metadata-records>` at build time.
2. **Column Instances**: Synthesized dynamically based on field references and usage rules (borrowed from `cwtwb`'s `FieldRegistry`), eliminating 210 lines of declarative overhead.
3. **Folders**: The compiler reads folder group headers in `calculations.yaml` and `columns.yaml` and synthesizes the `<folder><folder-item/></folder>` XML tree automatically.
4. **Formula Cross-References**: Cross-references to `[slug]` inside formulas are dynamically resolved to their compiled Tableau IDs (`[Calculation_{slug}]` or `id`) at build time.

---

## 3. Summary of Line Count Impact

Applying this architecture to the reference flatfile capability ([`CAT-01-DATASOURCES/01-local-flatfile`](file:///Users/agy/Documents/github/coding_projects/tableau_unpacker/catalog/capabilities/CAT-01-DATASOURCES/01-local-flatfile)):

| Component | Legacy AST (`kpis.yaml`) | Modular TaC Architecture | Reduction |
| :--- | :--- | :--- | :--- |
| **Connection & Metadata** | 832 lines | `datasource.yaml` (~15 lines) | **-98%** |
| **Extract Definition** | 903 lines | Synthesized at build time | **-100%** |
| **Folders** | 394 lines | Synthesized from folder headers | **-100%** |
| **Column Instances** | 210 lines | Synthesized at build time | **-100%** |
| **Calculations** | 728 lines | `calculations.yaml` (~85 lines) | **-88%** |
| **Physical Columns** | 185 lines | `columns.yaml` (~15 lines) | **-92%** |
| **Archetypes** | 0 lines | `archetypes.yaml` (~30 lines) | +30 lines |
| **Total Lines** | **3,648 lines** | **~145 lines** | **~96% Reduction** |
