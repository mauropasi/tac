# Tableau YAML Format — Forum 2: Decisions, Debate & Recommendation

> [!NOTE]
> This replaces the document from the first forum. That version overstated consensus in a few places (ordering, role inference for calculations, folders). This one only records an agreement where the agents stated it in their final tables.

## Setup

| Agent | Persona | Model |
| :--- | :--- | :--- |
| **Alex** | Compiler and tooling engineer: strict schemas, determinism, no heuristics | Claude Opus 5.5 (inherited) |
| **Marcus** | Enterprise Tableau architect: XML fidelity, governance, zero-break republishing | Gemini Pro |
| **Maya** | Analytics engineer: dbt-style ergonomics, DRY, convention over configuration | Gemini Pro |

**Format:** an opening round, then one rebuttal round with explicit concessions and a final-position table from each agent. No agent read the repo or any earlier document. Each was asked to tag claims about Tableau's behaviour with a confidence level.

> [!WARNING]
> **Caveat on the outcome:** most concessions moved toward Alex. One reason is that his arguments were the most concrete; the LOD counterexample, the rename analysis and the "who owns a cross-domain calc" question all landed. Two other reasons are less flattering: he was played by the strongest model, and his persona was the one built around rigour. Maya in particular gave up nearly every position. So read the convergence as "the strict positions survived scrutiny", not as three independent experts agreeing.

---

## Final scoreboard

| # | Decision | Alex (final) | Marcus (final) | Maya (final) | Status |
| :-- | :--- | :--- | :--- | :--- | :--- |
| 1 | File decomposition | F: fixed optional sections, each can be root key / file / directory; files combined with no overlaps allowed | F (moved from mandatory 8 files) | F (moved from domain split) | ✅ **Consensus** |
| 2 | Folders | `folder:` on field + **required** `folders:` declaration + optional validated `order:` | Central block + field refs (block mandatory for ordering) | Field `folder:` + **optional** central block | 🟡 Near-consensus (required vs optional declaration) |
| 3 | Role | Explicit `role:` + `type:` enums (direct or via named type) | Explicit `role:` + `type:` | Explicit `role:` (moved from heuristics) | ✅ **Consensus** |
| 4 | Semantic types | `types:` + separate `formats:` registry, composed, no `extends:`, versioned imports | Flat single-level formats, no inheritance | Flat, no inheritance (moved from cascading) | ✅ **Consensus** on flat/no cascade; 🟡 detail |
| 5a | Keys | snake_case slugs | snake_case slugs | snake_case slugs | ✅ **Consensus** |
| 5b | Captions | Omitted ⇒ no caption emitted | Explicit `caption:` | Title-case slug if omitted | 🔴 **Open** |
| 5c | Internal calc IDs | `emitted_name = tableau_name ?? slug` + check-only snapshot | Automated **lockfile** | Alex's model (moved from hash) | 🟡 2 vs 1 |
| 6 | Ordering | Canonical emission + explicit sequences (hierarchy levels, folder `order:`) | Explicit lists in folders | Alphabetical + `display_order` overrides | ✅ **Consensus** in effect |
| 7 | Explicitness | Closed schema; omitted ⇒ not emitted | Same (conceded "omit = don't emit") | Strict, but wants caption defaults | ✅ Consensus except captions |
| 8 | Logical layer | Dedicated `model`; relationships ≠ joins; two-sided cardinality/RI enums | Dedicated `model` | Dedicated `model` | ✅ **Consensus** |
| 9 | Parameters | Own namespace, slug keys, compiler emits `[Parameters].[…]` | Own namespace, `[Parameters].[slug]` keys | Own namespace (moved from inline) | ✅ on namespace; 🟡 key syntax |
| 10 | Hierarchies / sets / groups / bins / aliases | Aliases inline; groups/bins as calc kinds; hierarchies & sets own namespaces | Same (conceded) | Dedicated hierarchies + sets_and_groups files | 🟡 2 vs 1 on groups |
| 11 | Filters & extract | Own namespaces; extract may inline; **RLS filters must be own file** | Own namespaces | Own files (moved, for CODEOWNERS on RLS) | ✅ **Consensus** |

---

## Decision-by-decision

### 1. File decomposition
- **Opening:**
  - Marcus wanted the 8-file package.
  - Maya wanted files split by business domain.
  - Alex wanted a fixed set of sections, with the compiler accepting one file or many.
- **Decisive arguments:**
  - Alex asked which domain file owns a calc that uses columns from two domains. There's no deterministic answer.
  - Maya replied that teams own domains, not XML element types. Alex conceded this.
- **Synthesis (Alex's final):** each section (`columns`, `calculations`, …) can be a key in the root file, a file, or a **directory** (`calculations/finance.yaml`, `calculations/marketing.yaml`). The compiler combines everything with one rule:
  - No overlaps: the same key in two places is a hard error.
  - Nothing is deep-merged.
  - Filenames mean nothing to the compiler.
- **Still rejected:** splitting by domain *across* sections, e.g. a single `finance.yaml` holding columns, calcs, params and filters.

### 2. Folders
- **Marcus's concern:** if each field carries a `folder:` string, the truth is spread across fields and a typo creates a rogue folder.
- **Alex's answer:**
  - Fields reference a **declared** folder slug, so a typo fails to compile.
  - Seeing a folder's contents in one place is a *view*, which the compiler or editor can show.
  - A manifest that lists members duplicates membership and makes "add one metric" a two-file edit.
- **Remaining gap:** whether the central declaration is required (Alex) or optional (Maya).

### 3. Role
- **Maya retracted** inferring role from the formula or data type. The deciding counterexample was Alex's `{FIXED [cust]: MIN([date])}`: it contains an aggregate but is a dimension.
- **Name-based guesses fail too:** `zip_code`, `order_id_count`, numeric GL accounts.
- **Agreed:** `role` and `type` are separate XML attributes (high confidence) and are declared explicitly, either on the field or through an explicitly referenced type.

### 4. Reusable types
- **Maya dropped cascading presets** after Alex's "action at a distance" argument: edit a global default and 40 data sources change with no diff in their repos.
- **Maya's real point survived:** without inheritance you get `currency_usd` and `currency_usd_thousands` duplicating datatype, role and aggregation just to change the format.
- **Alex's fix is composition, not inheritance:** a separate `formats:` registry (Marcus's idea), referenced by types. Fields may override a type's attributes one level deep. A field resolves from at most three explicit places: the field, its type, and the type's format.

### 5. Identifiers
- **Keys:** snake_case slugs, unanimously.
- **Internal calc IDs** were the most substantive exchange:
  - **Marcus (high confidence):** renaming a calc in Desktop changes only `caption`. Workbooks bind to the internal `name`, so a slug rename that changes the emitted name breaks every connected workbook.
  - **Alex** conceded that this flaw existed in his opening.
  - His fix is to pin the name in the source: `tableau_name: gross_margin`, so the emitted name is `tableau_name ?? slug`.
  - He added a **check-only** `published_names.snapshot`. The build fails if a previously published name disappears, unless you pin it or pass `--allow-break`.
- **Why Alex rejects the lockfile as a compiler input:**
  - The same YAML could produce different XML depending on a side file.
  - Deleting the file, or resolving a merge conflict by "take theirs", silently re-mints IDs.
  - Maya sided with Alex; Marcus held out.
- **Captions:** unresolved. The options are explicit (Marcus), omitted ⇒ none emitted (Alex), or title-cased from the slug (Maya; Alex's objection is that `arr_usd` becomes "Arr Usd").

### 6. Ordering
- **Converged** on emitting the XML in canonical sorted order, with order expressed only as explicit lists where it means something: hierarchy levels and folder item order.
- **Against YAML insertion order:** YAML mappings are formally unordered (high confidence), and auto-formatters reorder keys.
- **Factual dispute:**
  - Alex: the Data pane sorts by name by default (medium-high confidence).
  - Marcus: true, but users can switch to data-source order, and the `<folder-item>` sequence is what designers curate.

### 7. Explicitness
- **Agreed rule:** omitted ⇒ attribute **not emitted**, so Tableau applies its own default. The compiler never invents values.
- **Allowed defaults:** only deterministic identity ones, e.g. `remote_name` = slug exactly (case-sensitive), and an error if no such column exists.

### 8. Logical layer
- **Unanimous:** a dedicated `model` section with relationships kept separate from physical joins.
- **Alex's syntax:** two-sided `cardinality: {left: many, right: one}` and `referential_integrity: {left: some, right: all}`. He is low confidence on the exact XML attribute names.

### 9. Parameters
- **Unanimous:** parameters get their own section.
- **Slug keys vs `[Parameters].[slug]` keys:** Alex argues collisions are already impossible because parameters sit in a separate section. He offers a lint banning the same slug as both a parameter and a field.

### 10. Hierarchies, sets, groups, bins, aliases
- **Alex's rule:** inline if it's an attribute of an existing element; a separate section if it has its own identity.
  - **Aliases:** inline on the column (they are children of `<column>`, high confidence).
  - **Groups and bins:** derived-field kinds in `calculations`.
  - **Hierarchies and sets:** their own sections. A hierarchy spans fields; Maya conceded this.
- **Maya** still prefers a separate file for groups, on readability grounds (a group with 50 members).

### 11. Filters & extract
- **Unanimous:** row-level-security filters must be isolated so they get their own CODEOWNERS review.
- **Alex** allows small projects to put extract config in the root file.

---

## My recommendation

I'd adopt the converged design, and settle the open points like this:

| Open point | Recommendation | Why |
| :--- | :--- | :--- |
| Folder declaration | **Required** | Costs one line per folder and turns typos into compile errors. That fits the strict schema everyone accepted. |
| Captions | **Required on calculations, optional on columns** | An uncaptioned calc would show its slug (`gross_margin`) in the Data pane. An uncaptioned column shows its database name, which is usually what you want. This avoids title-casing guesses without boilerplate on every column. |
| Internal IDs | **Emitted name = optional `id:` if present, otherwise the slug.** Renaming a slug is a breaking change by design; rename the `caption:` instead. `id:` exists so imported calcs keep their existing `Calculation_…` name. | Same mechanism the forum converged on (Alex called it `tableau_name`), but it isn't needed as a rename workaround: captions cover renames, just as in Tableau Desktop. No snapshot file needed; a CI check for removed slugs is optional. |
| Parameter keys | **Slug keys** | The compiler emits the `[Parameters].[…]` form. |
| Groups | **In `calculations` as `kind: group`** | Long member lists can still go in their own file, because a section can be a directory. That answers Maya's readability concern for free. |
| RLS filters | **`filters` always in its own file** | Simpler than Alex's rule of detecting user functions in formulas. Any data-source filter is security-relevant. |
| Type library imports | **Defer to v2** | Local `types` + `formats` cover v1. Add versioned imports when a second data source actually needs them. |
| Folder nesting | **Single-level folder slugs until verified** | Alex believes the Data pane has one folder level (medium-high confidence). My first-forum examples assumed nested folders and shouldn't be relied on. |

### Blueprint

```text
datasources/corporate_finance/
├── datasource.yaml        # connection, initial SQL, extract (inline OK)
├── model.yaml             # logical tables, relationships, physical joins
├── types.yaml             # types + formats
├── folders.yaml           # folder declarations (+ optional order lists)
├── columns.yaml           # physical column metadata, aliases, geo roles
├── calculations/          # a section can be a directory, owned per domain
│   ├── finance.yaml
│   └── marketing.yaml
├── parameters.yaml
├── hierarchies.yaml
├── sets.yaml
└── filters.yaml           # always separate: CODEOWNERS = security reviewers
```

```yaml
# types.yaml
formats:
  usd:   'c"$"#,##0.00'
  usd_k: 'c"$"#,##0,"K"'
  pct1:  '0.0%'
types:
  currency:   { datatype: real,    role: measure,   type: quantitative, aggregation: sum, format: usd }
  ratio:      { datatype: real,    role: measure,   type: quantitative, aggregation: avg, format: pct1 }
  identifier: { datatype: integer, role: dimension, type: nominal }

# folders.yaml
folders:
  pnl:
    caption: "P&L"
    order: [gross_revenue, net_revenue, gross_margin_pct]   # must be an exact permutation of members
  audit: { caption: "Audit" }

# columns.yaml
columns:
  gross_revenue:
    remote_name: RAW_SALES_AMT
    type: currency
    folder: pnl
    caption: "Gross Revenue"
  status_code:
    remote_name: STATUS_CD
    type: identifier
    folder: audit
    aliases: { 1: "Active", 2: "Suspended" }

# calculations/finance.yaml
calculations:
  net_revenue:
    caption: "Net Revenue"
    type: currency
    folder: pnl
    formula: "SUM([gross_revenue]) - SUM([discounts])"
  gross_margin_pct:
    id: "[Calculation_5910214152824832]"   # imported calc: keeps the name published workbooks bind to
    caption: "Gross Margin %"
    type: ratio
    folder: pnl
    formula: "[gross_profit] / [net_revenue]"
  region_group:
    kind: group
    source: region
    caption: "Region Group"
    role: dimension
    type: nominal
    groups: { EMEA: [France, Germany], Americas: [United States, Canada] }

# parameters.yaml
parameters:
  target_margin:
    caption: "Target Margin"
    datatype: real
    value: 0.3
    domain: { range: { min: 0, max: 1, step: 0.01 } }

# hierarchies.yaml
hierarchies:
  geography:
    caption: "Geography"
    levels: [country, state, city]
```

---

## Must verify before freezing the spec

Every agent hedged on these points. Settle each one with golden fixtures exported from Tableau Desktop/Server (round-trip a real `.tds` through the compiler), not with more debate:

1. **Calc names:** do non-`Calculation_…` internal names (e.g. `[gross_margin]`) behave correctly on Tableau Server and in connected workbooks? Marcus says high confidence they do; Alex medium.
2. **Default sort:** does the Data pane sort by name by default, and when is the `<folder-item>` order honoured?
3. **Folder nesting:** does the Data pane support nested folders, or one level only?
4. **Relationship XML:** exact XML for relationships: `<object-graph>` structure and the cardinality / referential-integrity attribute names.
5. **Parameters in `.tds`:** how parameters are serialised in a published `.tds` versus a workbook.
6. **Groups, bins and sets:** exact XML (`categorical-bin` / `bin` classes, set elements).
7. **Hierarchy membership:** can a field belong to more than one hierarchy?
8. **Filter nesting:** how data-source filters and extract filters nest in XML.

> [!IMPORTANT]
> The "missing constructs" XML snippets from the earlier session were generated by the model and have not been checked against real files. Use them as a checklist of *what* to support, not as a reference for *how* Tableau encodes it.
