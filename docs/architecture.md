# Architecture & Technical Design (`tac`)

## 1. System Objective

`tac` treats declarative YAML as the source of truth for Tableau:
1. **Author** data sources (connections, logical/physical tables, columns, calculations, parameters, filters) in clean, slug-keyed YAML.
2. **Validate** specifications before compilation via `pydantic` closed-schema validation and semantic/referential checks.
3. **Compile** YAML specifications deterministically into canonical, XSD-compliant Tableau XML (`.tds`), free of volatile GUID or attribute-order churn.
4. **Bootstrap** existing `.tds` / `.tdsx` assets into YAML (`tac-cli decompile`) as a one-time onboarding path so teams never start from a blank file.

---

## 2. Pipeline Architecture

```text
  ┌─────────────────────────────────────────┐     ┌─────────────────────────┐
  │       Declarative YAML Spec(s)          │◄────┤  Existing .tds / .tdsx  │
  │  (Git PRs, AI agents, dbt / CI hooks)   │     │   (One-time bootstrap   │
  └────────────────────┬────────────────────┘     │    via `tac-cli decompile`) │
                       │                          └────────────┬────────────┘
                       ▼                                       │
  ┌─────────────────────────────────────────┐                  │
  │           Validation Layer              │                  │ `xml_to_ir()`
  │  1. Semantic & referential rules        │                  │ + `ir_to_dsl()`
  │     (slugs, `()[]{}` balance, refs)     │                  │
  │  2. Strict Pydantic schema (optional)   │                  │
  └────────────────────┬────────────────────┘                  │
                       │ `dsl_to_ir()`                         │
                       ▼                                       │
  ┌─────────────────────────────────────────┐                  │
  │     Intermediate Representation (IR)    │◄─────────────────┘
  │  - Decouples YAML syntax from XML       │
  │  - Resolves `[slug]` -> XML identifiers │
  │  - Enforces Desktop & Cloud VizQL rules │
  │  - Synthesizes `<metadata-records>`     │
  └────────────────────┬────────────────────┘
                       │ `emit_datasource_ir()`
                       ▼
  ┌─────────────────────────────────────────┐
  │   XML Emitter & Canonicalizer Layer     │
  │  - Strict Tableau XSD element sequence  │
  │  - Deterministic attribute sorting      │
  └────────────────────┬────────────────────┘
                       │
                       ▼
  ┌─────────────────────────────────────────┐
  │         Canonical `.tds` XML            │
  │  (Optional `.tdsx` ZIP via `tac-cli bundle` │
  │   or publish via Tableau REST API)      │
  └─────────────────────────────────────────┘
```

### Pipeline Module Map

Each pipeline stage maps 1-to-1 to a clean module under `src/tac/`:

| Stage | Direction | Module | Entrypoint |
| :--- | :--- | :--- | :--- |
| **1. Validate YAML** | `YAML -> Errors` | `src/tac/dsl/validator.py` | `validate_datasource()` |
| **2. Parse YAML** | `YAML -> IR` | `src/tac/compiler/datasource/dsl_to_ir.py` | `dsl_to_ir()` |
| **3. Domain Models** | Typed `@dataclass` IR | `src/tac/ir/schema/` | `DataSourceIR` |
| **4. Engine Rules** | `IR -> IR` (in-place) | `src/tac/ir/rules.py` | `enforce_engine_invariants()` |
| **5. Emit XML** | `IR -> XML` | `src/tac/compiler/datasource/ir_to_xml.py` | `emit_datasource_ir()` |
| **6. Parse XML** | `XML -> IR` | `src/tac/decompiler/datasource/xml_to_ir.py` | `xml_to_ir()` |
| **7. Emit YAML** | `IR -> YAML` | `src/tac/decompiler/datasource/ir_to_dsl.py` | `ir_to_dsl()` |
| **8. Archive Packaging** | `Archive <-> Files` | `src/tac/bundler.py` | `ArchiveHelper` |

---

## 3. Specification Modules

### 3.1 Standalone or Embedded Data Source (`<name>.yaml` / `datasource.yaml`)
Encapsulates connection details, logical/physical tables, columns, aliases, and calculations using clean slugs (see [Data Sources Guide & Schema Reference](datasources.md) for the complete specification):

```yaml
name: superstore_analytics
caption: Superstore Analytics
connection:
  type: postgres
  server: dw.internal.corp
  database: analytics_prod
tables:
  fact_orders:
    model: fact_orders
models:
  fact_orders:
    type: source_table
    table_name: fact_orders
    schema: public
columns:
  region:
    data_type: string
    role: dimension
    label: Region
    aliases:
      NA: North America
  sales:
    data_type: real
    role: measure
    aggregation: sum
    label: Sales
  profit:
    data_type: real
    role: measure
    aggregation: sum
    label: Profit
calculations:
  profit_ratio:
    data_type: real
    role: measure
    type: quantitative
    label: Profit Ratio
    formula: |
      SUM([profit])
      /
      NULLIF(SUM([sales]), 0)
```

### 3.2 `parameters.yaml`
Global parameters can be declared inline under `parameters:` or extracted into a modular `parameters.yaml` file:

```yaml
parameters:
  growth_target:
    data_type: real
    value: 1.15
    domain_type: range
    label: Growth Target
    range:
      min: 0.5
      max: 2.0
      granularity: 0.05
```

### 3.3 Workbook Modules *(WIP — see [Workbooks](workbooks.md))*
Compiler and decompiler workbook pipeline modules (`src/tac/{compiler,decompiler}/workbook/`) orchestrate modular `.twb` decomposition across `workbook.yaml`, `datasources/`, `worksheets/`, and `dashboards/` via `WorkbookIR`, delegating embedded datasource transformations directly to the datasource pipeline via composition ahead of formal `v0.2` worksheet/dashboard schema stabilization.

---

## 4. Determinism & Engineering Invariants

| Invariant | Description | Verification Method |
| :--- | :--- | :--- |
| **Deterministic Compilation** | Compiling the same YAML spec always produces byte-for-byte identical XML. | Sorted XML attributes, sorted metadata records, canonical XSD sequence. |
| **Bootstrap Idempotence** | `decompile(compile(decompile(src))) == decompile(src)` | Verified via `test_roundtrip_idempotence` in `tests/test_tac.py`. |
| **Desktop Compatibility** | Compiled `.tds` artifacts conform to Tableau's strict element ordering (`<connection>`, `<aliases>`, `<column>`, `<group>`, `<drill-paths>`, `<folders-common>`, `<extract>`, `<layout>`). | Validated against Tableau 2020.2+ `<object-graph>` & `<metadata-records>` rules. |
| **Minimal Dependencies** | Core XML, ZIP, and CLI logic uses Python's standard library (`xml.etree.ElementTree`, `zipfile`, `json`, `re`); only `pydantic` and `ruamel.yaml` are required. | Fast, predictable installs in CI containers without custom parser/validator drift. |

---

## 5. Public Contract & Design Philosophy: CLI-First

`tac` follows a **CLI-first, Declarative-first** product philosophy (modeled after `dbt`, `terraform`, and `ruff`):

### 5.1 What is Public (SemVer Guaranteed)
1. **The YAML Specification**: The syntax, schema keys, and semantic rules for `.yaml` data sources (and future workbook/dashboard specs).
2. **The Command Line Interface**: Command names, flags, exit codes (`0` for success, non-zero for validation/compile errors), and stdout/stderr behavior for `tac-cli validate`, `tac-cli compile`, `tac-cli decompile`, `tac-cli bundle`, `tac-cli unbundle`.

### 5.2 What is Internal (No Public Python SDK)
- All Python modules under `src/tac/` exist strictly to implement the CLI and compiler pipeline.
- Classes, methods, and internal functions are not guaranteed as a public API contract across versions.
- Python codebases integrating with `tac` should invoke the CLI via subprocess, container, or CI/CD step rather than importing internal classes.

### 5.3 Engineering Invariant for Future Features
When adding new capabilities (e.g., worksheets, dashboards, project manifests):
1. **Start with the YAML**: Design the cleanest, most diff-friendly declarative syntax.
2. **Expose via CLI**: Wire the feature into `tac-cli validate`, `tac-cli compile`, and `tac-cli decompile`.
3. **Do not build fluent Python builders**: Do not spend engineering effort designing programmatic Python builder APIs (e.g., `WorkbookBuilder()`). The YAML file *is* the source of truth.
