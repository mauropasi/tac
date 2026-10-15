# Tableau DSL Semantic Specification (v1.0)

This document is the normative specification for **Tier 2 Semantic Validation** in the Tableau Data Source DSL. 

While **Tier 1 (Syntax & Structure)** is validated at authoring time by the JSON Schema LSP, this specification governs document-level invariants, cross-entity relationships, symbol resolution, and Tableau logical constraints that cannot be resolved tree-locally.

---

## 1. Validation Architecture Overview

The compiler adheres to a strict 3-tier validation pyramid:

```
                  ┌───────────────────────────────┐
                  │            TIER 3             │
                  │   Tableau Calculation Engine  │  (Publish-time / Desktop)
                  │   - Circular calculation DAGs │
                  │   - LOD expression legality   │
                  │   - Live database auth        │
                  └───────────────┬───────────────┘
                                  │
                  ┌───────────────┴───────────────┐
                  │            TIER 2             │
                  │   Document Semantic Validator │  (Local Compiler CLI)
                  │   - Cross-entity invariants   │
                  │   - Referential symbol tables │
                  │   - Structural cardinality    │
                  └───────────────┬───────────────┘
                                  │
                  ┌───────────────┴───────────────┐
                  │            TIER 1             │
                  │     JSON Schema (Draft 2020)  │  (In-Editor / LSP)
                  │   - Type checking, enums      │
                  │   - Local `if/then` rules     │
                  │   - Typo prevention (closed)  │
                  └───────────────────────────────┘
```

Any conformant compiler implementation **MUST** evaluate all Tier 2 invariants prior to generating XML data source artifacts (`.tds`/`.tdsx`). If any invariant is violated, compilation **MUST** abort with the specified diagnostic code.

---

## 2. Invariant Rules Catalog

### 2.1 Identity & Namespace Rules (`SEM-ID`)

#### `SEM-ID-001`: Disjoint Field Slugs
* **Invariant:** Slugs declared under `columns` and `calculations` MUST be mutually disjoint.
* **Rationale:** In Tableau Data Sources, warehouse columns and calculated fields share a single unified field namespace. A calculation cannot overwrite or shadow a physical column of the same identifier.
* **Error Code:** `ERR_DUPLICATE_FIELD_SLUG`
* **Trigger Condition:** $\text{keys}(\text{columns}) \cap \text{keys}(\text{calculations}) \neq \emptyset$.
* **Invalid Example:**
  ```yaml
  columns:
    gross_margin:
      data_type: real
      role: measure
  calculations:
    gross_margin: # VIOLATION: Collides with column slug
      formula: "[revenue] - [cost]"
      role: measure
  ```
* **Expected Diagnostic:**
  > `[ERR_DUPLICATE_FIELD_SLUG] Slug 'gross_margin' is declared in both columns and calculations. Field slugs must be globally unique across fields.`

---

#### `SEM-ID-002`: Isolated Parameter Namespace
* **Invariant:** Slugs declared under `parameters` MAY share a name with a field in `columns` or `calculations`.
* **Rationale:** Tableau isolates parameters into a dedicated `[Parameters].[Param_Name]` namespace. A parameter `discount_rate` does not collide with a metric `discount_rate`.
* **Status:** Permitted by design.

---

#### `SEM-ID-003`: Unique Remote Name Mapping
* **Invariant:** No two entries under `columns` may declare the exact same `remote_name` unless one is explicitly aliased through custom SQL.
* **Rationale:** Tableau's physical metadata pipeline cannot distinguish duplicate unaliased projections of the same underlying table column.
* **Error Code:** `ERR_DUPLICATE_REMOTE_NAME`
* **Invalid Example:**
  ```yaml
  columns:
    customer_id:
      remote_name: "CUST_ID"
      data_type: integer
      role: dimension
    alt_customer_id:
      remote_name: "CUST_ID" # VIOLATION: Duplicate mapping to raw warehouse column
      data_type: integer
      role: dimension
  ```

---

#### `SEM-ID-004`: Slug Character Format
* **Invariant:** All entity keys MUST match the regular expression `^[a-z][a-z0-9_]*$`.
* **Rationale:** Enforces clean, deterministic snake_case identifiers and prevents unescaped XML/formula character bugs.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via `propertyNames: { pattern: "^[a-z][a-z0-9_]*$" }` and confirmed by the compiler.
* **Error Code:** `ERR_INVALID_SLUG_SYNTAX`

---

### 2.2 Referential Integrity & Symbol Resolution (`SEM-REF`)

#### `SEM-REF-001`: Hierarchy Field Existence
* **Invariant:** Every string in `hierarchies.<slug>.fields` MUST resolve to an existing slug in `columns` or `calculations`.
* **Rationale:** A drill-down hierarchy cannot reference a non-existent field.
* **Error Code:** `ERR_UNRESOLVED_HIERARCHY_FIELD`
* **Invalid Example:**
  ```yaml
  hierarchies:
    geography:
      fields: [country, state, non_existent_city] # VIOLATION
  ```
* **Expected Diagnostic:**
  > `[ERR_UNRESOLVED_HIERARCHY_FIELD] Hierarchy 'geography' references unknown field 'non_existent_city'.`

---

#### `SEM-REF-002`: Filter Target Field Existence
* **Invariant:** `filters.<slug>.field` MUST resolve to an existing slug in `columns` or `calculations`.
* **Rationale:** Data source and row-level security filters must attach to a valid field in the model.
* **Error Code:** `ERR_UNRESOLVED_FILTER_FIELD`
* **Invalid Example:**
  ```yaml
  filters:
    active_status:
      field: is_active_flag # VIOLATION: 'is_active_flag' not in columns or calculations
      values: [true]
  ```

---

#### `SEM-REF-003`: Set Dimension Existence
* **Invariant:** `sets.<slug>.field` MUST resolve to an existing slug in `columns` or `calculations`.
* **Rationale:** A Tableau set represents a discrete subset of members belonging to a specific dimension.
* **Error Code:** `ERR_UNRESOLVED_SET_FIELD`

---

#### `SEM-REF-004`: Group Target Existence
* **Invariant:** `groups.<slug>.field` MUST resolve to an existing slug in `columns` or `calculations`.
* **Rationale:** Groups cluster categorical values of an existing field.
* **Error Code:** `ERR_UNRESOLVED_GROUP_FIELD`

---

### 2.3 Analytical & Structural Constraints (`SEM-STR`)

#### `SEM-STR-001`: Singular Filter per Field
* **Invariant:** At most **one** filter item may target any given field slug.
* **Rationale:** Tableau Data Source filters combine all inclusion/exclusion rules for a single dimension into a single XML `<filter>` element. Multiple competing YAML filter declarations targeting the same column cause nondeterministic XML generation or corrupted data source queries.
* **Error Code:** `ERR_MULTIPLE_FILTERS_ON_FIELD`
* **Invalid Example:**
  ```yaml
  filters:
    filter_emea:
      field: region
      values: ["EMEA"]
    filter_americas: # VIOLATION: 'region' already filtered above
      field: region
      values: ["AMER"]
  ```
* **Expected Diagnostic:**
  > `[ERR_MULTIPLE_FILTERS_ON_FIELD] Duplicate filter on field 'region' found in 'filter_americas'. Field is already filtered by 'filter_emea'. Tableau data sources permit at most one filter per field.`

---

#### `SEM-STR-002`: Hierarchy Dimension Exclusivity
* **Invariant:** All fields referenced by `hierarchies.<slug>.fields` MUST have `role: dimension`.
* **Rationale:** In Tableau, measures cannot participate in drill-down hierarchies.
* **Error Code:** `ERR_MEASURE_IN_HIERARCHY`
* **Invalid Example:**
  ```yaml
  columns:
    country:
      data_type: string
      role: dimension
    revenue:
      data_type: real
      role: measure
  hierarchies:
    geo_drilldown:
      fields: [country, revenue] # VIOLATION: revenue is a measure
  ```

---

#### `SEM-STR-003`: Flat Folder Topology
* **Invariant:** Folder names in `folder:` tags and `folders:` sequence MUST NOT contain path delimiters (`/`, `\`, `>`).
* **Rationale:** Tableau Desktop Data Pane natively supports only flat folder namespaces. Nested folder paths create confusing display artifacts.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via regex pattern `^[^/\\\\]+$` and verified in compiler semantics.
* **Error Code:** `ERR_NESTED_FOLDER_UNSUPPORTED`

---

### 2.4 Type & Property Compatibility (`SEM-TYP`)

#### `SEM-TYP-001`: Sort on Dimensions Only
* **Invariant:** The `sort:` configuration block MUST NOT be specified on any field where `role: measure`.
* **Rationale:** Tableau default member sorting dictates discrete value display ordering. Continuous numeric measures do not possess discrete member sort tables.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via conditional `if: { role: measure } then: { properties: { sort: false } }`.
* **Error Code:** `ERR_SORT_ON_MEASURE`

---

#### `SEM-TYP-002`: Aggregation Type Compatibility
* **Invariant:** Fields with `data_type: string`, `data_type: boolean`, or `data_type: spatial` MUST NOT specify mathematical aggregations (`sum`, `avg`, `median`). Allowed aggregations for these types are: `count`, `countd`, `min`, `max`, `attr`, `none`.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via conditional schema.
* **Error Code:** `ERR_INCOMPATIBLE_AGGREGATION`

---

#### `SEM-TYP-003`: Parameter Range Type Compatibility
* **Invariant:** A parameter with a `range:` specification MUST have `data_type` set to `integer`, `real`, `date`, or `datetime`.
* **Rationale:** String and boolean parameters cannot have numeric min/max boundaries.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via conditional schema.
* **Error Code:** `ERR_INVALID_PARAMETER_RANGE_TYPE`

---

#### `SEM-TYP-004`: Date Options on Date Types Only
* **Invariant:** `date_options:` (e.g. `fiscal_year_start`, `start_of_week`) MUST NOT be specified on any field where `data_type` is not `date` or `datetime`.
* **Rationale:** Fiscal year calendars and week starts are meaningless on non-temporal fields (e.g. `customer_id` or `revenue`).
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via conditional schema: `if: { data_type: [string, integer, real, boolean, spatial] } then: { properties: { date_options: false } }`.
* **Error Code:** `ERR_DATE_OPTIONS_ON_NON_DATE`

---

#### `SEM-TYP-005`: Geographic Role on Dimensions Only
* **Invariant:** `geographic_role:` MUST NOT be declared on any field where `role: measure`.
* **Rationale:** Continuous quantitative metrics cannot serve as spatial geographic entities.
* **Enforcement:** Enforced in **Tier 1 (JSON Schema)** via conditional schema: `if: { role: measure } then: { properties: { geographic_role: false } }`.
* **Error Code:** `ERR_GEOGRAPHIC_ROLE_ON_MEASURE`

---

## 3. Conformance Test Suite Contract

To guarantee that any compiler refactoring complies with this specification, every rule is backed by a conformance test fixture pair under `tests/conformance/`:

```
tests/conformance/
├── SEM-ID-001/
│   ├── pass.yaml
│   └── fail.yaml          # Asserts ERR_DUPLICATE_FIELD_SLUG
├── SEM-REF-001/
│   ├── pass.yaml
│   └── fail.yaml          # Asserts ERR_UNRESOLVED_HIERARCHY_FIELD
├── SEM-STR-001/
│   ├── pass.yaml
│   └── fail.yaml          # Asserts ERR_MULTIPLE_FILTERS_ON_FIELD
└── SEM-TYP-001/
    ├── pass.yaml
    └── fail.yaml          # Asserts ERR_SORT_ON_MEASURE
```

Any code change submitted to the compiler repository **MUST** run and pass the full conformance test matrix in CI.
