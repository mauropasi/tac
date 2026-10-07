# Architecture & Technical Design: Tableau Unpacker (`tabpack`)

## 1. System Objective

To enable true **BI as Code** on top of Tableau by:
1. **Decomposing** monolithic `.twb` (Workbook) and `.tds` (Datasource) XML documents into human-readable, modular YAML specifications.
2. **Eliminating Git noise** caused by volatile non-functional elements (base64 raster thumbnails, transient window viewport coordinates, attribute churn).
3. **Deterministically compiling** the modular YAML specifications back into 100% valid, functionally equivalent Tableau XML artifacts.
4. **Enabling automated headless pipelines**: allowing AI agents, dbt hooks, and software engineers to edit calculations, metrics, or connections directly in Git Pull Requests without clickops in Tableau Desktop.

---

## 2. Component Architecture

```
                          ┌───────────────────────────┐
                          │   Monolithic Tableau File │
                          │       (.twb / .tds)       │
                          └─────────────┬─────────────┘
                                        │
                                        ▼
                          ┌───────────────────────────┐
                          │    XML Normalizer Layer   │
                          │  - Strip <thumbnails>     │
                          │  - Sanitize <windows>     │
                          │  - Canonicalize ordering  │
                          └─────────────┬─────────────┘
                                        │
                                        ▼
                          ┌───────────────────────────┐
                          │   Decomposition Engine    │
                          │        (Unpacker)         │
                          └─────────────┬─────────────┘
                                        │
      ┌──────────────────┬──────────────┴─────┬──────────────────┐
      ▼                  ▼                    ▼                  ▼
┌───────────────┐ ┌───────────────┐  ┌────────────────┐  ┌───────────────┐
│ workbook.yaml │ │ datasources/  │  │  worksheets/   │  │  dashboards/  │
│ (metadata,    │ │ - sales.yaml  │  │ - sales_by_    │  │ - executive_  │
│  manifest,    │ │ - params.yaml │  │   region.yaml  │  │   summary.yaml│
│  preferences) │ │               │  │ - trends.yaml  │  │ (layout tree) │
└───────┬───────┘ └───────┬───────┘  └────────┬───────┘  └───────┬───────┘
        │                 │                   │                  │
        └─────────────────┼───────────────────┴──────────────────┘
                          │
                          ▼
            [ Pull Request / Git Version Control ]
            - Review clear 2-line formula diffs
            - Automated CI validation
                          │
                          ▼
             ┌─────────────────────────┐
             │   Compilation Engine    │
             │        (Packer)         │
             └────────────┬────────────┘
                          │
                          ▼
             ┌─────────────────────────┐
             │ Canonical .twb / .tds   │
             │ (Deployed via REST API) │
             └─────────────────────────┘
```

---

## 3. Modular Specification Schema

### 3.1 `workbook.yaml`
Stores global document attributes and feature flags:
```yaml
type: tableau_workbook
version: "18.1"
source_build: "2024.1.0 (20241.24.0208.0337)"
source_platform: mac
change_manifest:
  - SheetIdentifierTracking
  - WindowsPersistSimpleIdentifiers
preferences: {}
```

### 3.2 `datasources/<slug>.yaml`
Encapsulates connection details, relations, columns, aliases, and calculations:
```yaml
name: federated.0superstore
caption: Superstore Analytics
connection:
  class: federated
  server: dw.internal.corp
  dbname: analytics_prod
  relation:
    name: fact_orders
    table: "[public].[fact_orders]"
    type: table
columns:
  - name: "[region]"
    caption: Region
    datatype: string
    role: dimension
    type: nominal
    aliases:
      NA: North America
calculations:
  - name: "[Calculation_ProfitRatio]"
    caption: Profit Ratio
    datatype: real
    role: measure
    type: quantitative
    formula: |
      SUM([profit])
      /
      NULLIF(SUM([sales]), 0)
```

### 3.3 `datasources/parameters.yaml`
Extracts all parameters into an easily discoverable spec:
```yaml
parameters:
  - name: "[Parameter_Growth]"
    caption: Growth Target
    datatype: real
    role: measure
    type: quantitative
    param_domain_type: range
    value: "1.15"
    range:
      min: "0.5"
      max: "2.0"
      step: "0.05"
```

### 3.4 `worksheets/<slug>.yaml`
Captures visualization logic:
```yaml
name: Sales by Region
mark: bar
rows: "[federated.0superstore].[sum:sales:qk]"
cols: "[federated.0superstore].[none:region:nk]"
encodings:
  color: "[federated.0superstore].[region]"
  tooltip: "[federated.0superstore].[sales]"
filters:
  - class: categorical
    column: "[federated.0superstore].[region]"
    function: member
    member: North America
```

### 3.5 `dashboards/<slug>.yaml`
Preserves layout hierarchies and container structures:
```yaml
name: Executive Summary
size:
  maxwidth: "1200"
  maxheight: "800"
  minwidth: "1200"
  minheight: "800"
  sizing-mode: fixed
layout:
  type: layout-basic
  children:
    - type: layout-flow
      param: vert
      children:
        - type: text
          text: Executive Performance Summary
        - type: layout-flow
          param: horiz
          children:
            - type: widget
              name: Sales by Region
            - type: widget
              name: Profit Overview
```

---

## 4. Determinism & Round-Trip Invariants

| Invariant | Description | Verification Method |
| :--- | :--- | :--- |
| **Idempotence** | `unpack(pack(unpack(wb))) == unpack(wb)` | Verified via `test_roundtrip_idempotence` (YAML byte-for-byte identical across cycles). |
| **Functional Equivalence** | A packed `.twb` opens in Tableau Desktop and renders identical views without schema errors. | Schema conformance & ElementTree structural validation. |
| **Noise Suppression** | Strips `<thumbnails>` and transient window positions on unpack. | Clean Git diffs without megabyte-scale base64 churn. |
| **Zero Dependencies** | Built using pure Python standard library (`xml.etree.ElementTree`, `json`, `re`). | Zero dependency drift; works out of the box in restricted CI runners. |
