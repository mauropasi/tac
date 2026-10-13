# Tableau as Code (`tac`): BI as Code for Tableau

> Decompile monolithic Tableau Workbooks (`.twb`) and Datasources (`.tds`) into modular, human-readable YAML specifications for clean Git Pull Requests and deterministic CI/CD compilation.

---

## The Problem
Tableau’s native `.twb` XML format is notoriously hostile to version control:
- **Base64 Raster Churn**: Every workbook save regenerates `<thumbnails>` containing thousands of lines of base64 PNG data. A one-pixel change generates a 1,500-line Git diff.
- **Transient UI Jitter**: Changing monitors or screen DPI alters `<windows>` coordinates, splitter positions, and selection IDs.
- **Monolithic Entanglement**: Data connections, calculations, worksheets, and dashboard layout containers are merged into a single multi-thousand-line XML file, making merge conflicts nearly impossible to resolve.

## The Solution
`tac` decompiles `.twb` and `.tds` files into a modular, Git-friendly structure:

```
my_workbook/
├── workbook.yaml                 # Root properties, versions, change-manifest
├── datasources/
│   ├── superstore_analytics.yaml # Connections, relations, columns, calculations
│   └── parameters.yaml           # Parameter definitions, ranges, allowable values
├── worksheets/
│   ├── sales_by_region.yaml      # Marks, shelves (rows/cols), encodings, filters
│   └── profit_overview.yaml
└── dashboards/
    └── executive_summary.yaml    # Layout containers (vert/horiz), sizes, widgets
```

### Git Diff: Before vs. After
Changing a single calculated field formula:
- **Raw `.twb`**: **+1,540 / -1,538 lines** (thumbnails replaced, window viewport coordinates shifted, XML tags churned).
- **With `tac`**: **+2 / -1 lines** in `datasources/superstore_analytics.yaml`:
  ```diff
  - formula: SUM([profit]) / SUM([sales])
  + formula: SUM([profit]) / NULLIF(SUM([sales]), 0)
  ```

---

## Quickstart & CLI Usage

### 1. Decompile a Workbook
```bash
python3 -m tac.cli decompile examples/sample_superstore.twb ./decompiled_superstore
```

### 2. Edit Specs in Code / Git
Edit formulas, parameters, shelves, or container layouts directly in VS Code or through an automated dbt pipeline or AI agent.

### 3. Compile Back into a Tableau Workbook
```bash
python3 -m tac.cli compile ./decompiled_superstore ./compiled_superstore.twb
```

### 4. Clean an Existing Workbook In-Place
Strips `<thumbnails>` and normalizes transient window noise without full decomposition:
```bash
python3 -m tac.cli clean my_dashboard.twb -o clean_dashboard.twb
```

### 5. Compare Two Decompiled Versions
```bash
python3 -m tac.cli diff ./decompiled_v1 ./decompiled_v2
```

---

## Python API

```python
from tac import TableauCompiler, TableauDecompiler

# Decompile
decompiler = TableauDecompiler.from_file("my_workbook.twb")
decompiler.decompile("my_workbook_specs")

# Compile
compiler = TableauCompiler("my_workbook_specs")
xml_content = compiler.compile()
with open("compiled_workbook.twb", "w") as f:
    f.write(xml_content)
```

---

## Running the Automated Test Suite

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The test suite validates:
1. Complete decomposition and compilation of `.twb` and standalone `.tds` files.
2. Canonical XML compilation.
3. Complete **round-trip idempotence**: `decompile(compile(decompile(wb))) == decompile(wb)`.
4. Command-line interface operation.

---

## Documentation
- [`notes.md`](./notes.md): Core vision and problem statement.
- [`docs/ecosystem_and_market_landscape.md`](./docs/ecosystem_and_market_landscape.md): In-depth comparison of official Tableau tools, community open-source (`cwtwb`, `tableau_tools`), and enterprise platforms (`Wiiisdom Ops`).
- [`docs/tableau_schema_deep_dive.md`](./docs/tableau_schema_deep_dive.md): Comprehensive analysis of Tableau XML tags, schemas, and noise suppression techniques.
- [`docs/architecture_and_design.md`](./docs/architecture_and_design.md): Technical design, schema models, and determinism guarantees.
- [`docs/datasource_architecture_decisions.md`](./docs/datasource_architecture_decisions.md): Architecture Decision Record (ADR) on Tableau as Code (TaC) datasource specifications, archetypes, and deterministic IDs.
