# Workbooks (WIP)

> **Status: Work in Progress (`v0.2+`)**
> In `v0.1`, Tableau Data Sources (`.tds` / `.tdsx`) are the supported, schema-validated surface. Declarative YAML workbook, worksheet, and dashboard schemas are under active design and are not yet part of the stable public interface.

---

## Design Direction

Workbook support extends the YAML-first datasource workflow to `.twb` files, representing a workbook as a modular directory so data models, worksheets, and dashboard layouts can be authored, validated in CI, and reviewed independently in Git:

```text
my_workbook/
├── workbook.yaml              # Document version, manifest flags, preferences, actions
├── datasources/
│   ├── revenue_model.yaml     # Embedded data sources (same DSL as standalone .tds)
│   └── parameters.yaml        # Global workbook parameters
├── worksheets/
│   ├── sales_by_region.yaml   # Marks, rows/cols shelves, encodings, sheet filters
│   └── profit_overview.yaml
└── dashboards/
    └── executive_summary.yaml # Sizing and container layout tree
```

An early prototype of this directory structure is available in [`examples/compile/unpacked_superstore/`](../examples/compile/unpacked_superstore/).

---

## Remaining Work Before Stable Release

1. **Typed YAML schema models** (`Workbook`, `Worksheet`, `Dashboard`, shelves, encodings, and layout zones) with strict closed-schema validation.
2. **Cross-file semantic validation** in `tac-cli validate` (verifying that worksheet shelves, encodings, and filters only reference declared datasource fields and parameters, and that dashboards only reference declared worksheets).
3. **Human-authored worksheet & dashboard DSL refinement** so common visual and layout changes produce minimal, readable diffs without leaking internal Tableau shelf tokens.
