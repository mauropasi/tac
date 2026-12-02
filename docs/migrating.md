# Migrating Existing Sources & Packaged Archives

`tac` is **YAML-first**: in normal operation, you edit YAML in Git, validate in CI (`tac-cli validate`), and compile `.tds` artifacts (`tac-cli compile`).

When adopting `tac` on an existing Tableau estate—or when testing data sources backed by local `.hyper` extracts—`tac` provides helpers to avoid cold starts and handle packaged ZIP containers.

---

## 1. Avoiding Cold Starts (`tac-cli decompile`)

If you already have `.tds` or `.tdsx` files in production, you do not need to write YAML specifications from scratch. Run `tac-cli decompile` once to generate a clean, slug-keyed YAML spec, commit the YAML to Git, and maintain the YAML going forward.

```bash
# Bootstrap a clean YAML spec directory from an existing .tds (or .tdsx) file
tac-cli decompile existing_source.tds ./specs

# Or write a single combined datasource.yaml file instead
tac-cli decompile existing_source.tds ./specs --single
```

By default, this writes `./specs/sources.yaml` (physical connections, extract, and models) and `./specs/semantics.yaml` (logical tables, relationships, columns, calculations, parameters, sets, groups, hierarchies, and filters) with normalized slugs, readable formulas, and volatile XML attributes stripped. Passing `--single` emits a single `./specs/datasource.yaml` instead. If `existing_source` is a packaged `.tdsx` containing embedded files (such as `Data/Extracts/*.hyper`), `tac-cli decompile` also extracts them into `./specs/assets/`.

### Preserving Internal Calculation IDs (`--preserve-ids`)

When Tableau Desktop creates a calculated field, it assigns a random internal XML identifier such as `[Calculation_192837465]`. Existing `.twb` workbooks connected to a published data source bind their worksheets to those internal IDs rather than display captions.

If you plan to **compile and overwrite an existing published data source** that live workbooks already depend on, pass `--preserve-ids` when bootstrapping:

```bash
tac-cli decompile existing_source.tds ./specs --preserve-ids
```

This records `id: "[Calculation_...]"` on each calculation in YAML while still giving you clean YAML slugs to author against. On `tac-cli compile`, those exact internal XML IDs are emitted so downstream workbooks do not break.

---

## 2. Packaged Archives & Local Extracts (`.tdsx`)

A `.tdsx` file is simply a standard ZIP archive containing a `.tds` XML document alongside local binary assets—most commonly a Tableau Hyper extract (`Data/Extracts/*.hyper`), custom shapes, or images.

`tac-cli bundle` and `tac-cli unbundle` do nothing magical: they are thin ZIP helpers that keep binary `.hyper` assets separate from your text-based YAML specs.

### Why Packaging Matters for Extract-Backed Sources

A standalone `.tds` file only stores XML metadata and relative file paths (for example, `Data/Extracts/orders.hyper`). If the `.hyper` file is not at that relative path—or if the data source points to a static extract or a production database unreachable from a developer laptop—Tableau Desktop cannot open the standalone `.tds` offline.

### Bundling a Compiled `.tds` with Local Assets

If you compile a YAML spec that uses a local `.hyper` extract and want a self-contained `.tdsx` to open in Tableau Desktop:

```bash
tac-cli compile ./specs ./output/orders.tds
tac-cli bundle ./output/orders.tds ./output/orders.tdsx --assets ./specs/assets
```

Where `--assets` points to the directory mirroring the archive's internal asset paths (e.g. `Data/Extracts/orders.hyper`).

### Inspecting Raw Archive Contents (`tac-cli unbundle`)

If you want to inspect the raw `.tds` XML inside a `.tdsx` archive prior to decompiling:

```bash
tac-cli unbundle existing_orders.tdsx ./extracted
# Writes ./extracted/original.tds and ./extracted/assets/...
```

