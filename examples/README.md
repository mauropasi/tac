# Examples

Examples are grouped by workflow.

```text
examples/
├── compile/      # YAML specs you author → compile to .tds
└── decompile/    # Existing Tableau files → decompile to YAML
```

> [!NOTE]
> **About opening compiled files in Tableau Desktop.** The `compile/` specs point to databases that don't exist on your machine (`acme-corp.snowflakecomputing.com`, `Data/Extracts/superstore.hyper`, …). They compile to valid `.tds` XML, but Tableau Desktop will ask for credentials or a missing extract when you open them. Their purpose is to show **what authoring a data source in YAML looks like**. To try `tac` end-to-end without a database, use the round trip in [Decompile](#decompile).

---

## Compile

YAML is the source of truth. `.tds` files are build artifacts: write them to `./output/` (gitignored), not back into `examples/`.

| Spec | Connection | What it demonstrates |
| :--- | :--- | :--- |
| [`compile/sample_datasource.yaml`](compile/sample_datasource.yaml) | Snowflake, with extract | The complete feature set: two tables joined by a logical relationship, an incremental extract, LOD calculation, range parameter, set, group, hierarchy, data source filter, fiscal date options, and folders. |
| [`compile/superstore.yaml`](compile/superstore.yaml) | Local Hyper file | Day-to-day column modelling: `remote_name` mapping from warehouse headers to snake_case slugs, currency/percent formats, default aggregations, geographic roles, and a calculation that references a parameter. |
| [`compile/unpacked_datasource/`](compile/unpacked_datasource/) | Snowflake, live | The directory layout (`<dir>/datasource.yaml`), a minimal spec (only connection, tables, calculations), and dimension member aliases. |

```bash
# Validate (fast; good for pre-commit and CI)
tac-cli validate examples/compile/sample_datasource.yaml

# Compile a single-file spec
tac-cli compile examples/compile/sample_datasource.yaml ./output/sample_datasource.tds

# Compile a spec directory
tac-cli compile examples/compile/unpacked_datasource ./output/unpacked_datasource.tds
```

An extract is just configuration on the data source (`extract: {enabled: true, refresh: …}`). `tac` compiles it into the `.tds`; it does not produce or package `.hyper` data. Packaging data files into a `.tdsx` is a separate, advanced step; see [Migrating & Packaged Archives](../docs/migrating.md).

### Workbook preview (`v0.2`, work in progress)

[`compile/unpacked_superstore/`](compile/unpacked_superstore/) shows the planned directory layout for workbooks (`workbook.yaml`, `datasources/`, `worksheets/`, `dashboards/`). Only data sources are part of the supported `v0.1` surface; the worksheet and dashboard formats will change. See [Workbooks (WIP)](../docs/workbooks.md).

---

## Decompile

Start from an existing Tableau file and get YAML back. `tac-cli decompile` accepts `.tds`, `.tdsx`, `.twb`, and `.twbx`; for packaged archives, embedded files (e.g. `.hyper` extracts) are written to `assets/`.

| File | What it demonstrates |
| :--- | :--- |
| [`decompile/sample_datasource.tds`](decompile/sample_datasource.tds) | A standalone multi-table data source. |
| [`decompile/sample_superstore.twb`](decompile/sample_superstore.twb) | A workbook split into `datasources/`, `worksheets/`, and `dashboards/` (`v0.2` preview). |

### Round trip (no database or Tableau install needed)

```bash
tac-cli decompile examples/decompile/sample_datasource.tds ./output/spec
tac-cli compile   ./output/spec ./output/roundtrip.tds
```

`roundtrip.tds` is semantically identical to the input. `tac` writes elements in a canonical order, so the first comparison may show reordered lines; running the cycle a second time produces a byte-identical file:

```bash
tac-cli decompile ./output/roundtrip.tds ./output/spec2
tac-cli compile   ./output/spec2 ./output/roundtrip2.tds
cmp ./output/roundtrip.tds ./output/roundtrip2.tds && echo "byte-identical"
```

Try your own files the same way: decompile a `.tds` from your Tableau Server, edit the YAML, recompile, and open the result in Tableau Desktop.
