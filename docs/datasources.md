# Data Sources Guide

This document introduces the canonical YAML specification for Tableau Data Sources (`.tds` and `.tdsx`) validated and compiled by **`tac`**.

- For browsable field-by-field tables, defaults, aliases, and enums, see the **[YAML Schema Reference](schema/README.md)** ([`sources.yaml`](schema/sources.md) + [`semantics.yaml`](schema/semantics.md)).
- For complete working examples, see [`examples/compile/sample_datasource.yaml`](../examples/compile/sample_datasource.yaml), [`examples/compile/superstore.yaml`](../examples/compile/superstore.yaml), and [`examples/README.md`](../examples/README.md).

---

## 1. Directory Structure

A Tableau data source can be represented either as a single YAML document or as a modular directory (deep-merged automatically by `tac validate` and `tac compile`):

### 1.1 Single-File Data Source Spec (`<slug>.yaml`)
Created with `tac init my_datasource --single`:
```text
my_datasource.yaml
```

### 1.2 Modular Data Source Directory (`<dir>/`)
Default layout created by `tac init <name>` and `tac decompile`:
```text
<spec_dir>/
├── sources.yaml                      # Physical layer: connections, extract, models
├── semantics.yaml                    # Semantic layer: identity, tables, relationships, columns, calculations, parameters, sets, groups, hierarchies, filters
├── parameters.yaml                   # (Optional) Shared parameter definitions
└── assets/                           # (Optional, for .tdsx packaged archives)
    └── Data/Extracts/*.hyper         # Local Hyper extracts
```

When using `--single` with `tac decompile`, a single combined file is emitted instead:
```text
<spec_dir>/
├── datasource.yaml                   # Complete canonical data source specification
└── assets/                           # (Optional, for .tdsx packaged archives)
    └── Data/Extracts/*.hyper
```

---

## 2. Complete Canonical Example

```yaml
# ==============================================================================
# 1. ROOT IDENTITY & CALENDAR CONFIG
# ==============================================================================
name: retail_sales_analytics
caption: Snowflake Revenue Model
version: "18.1"
description: "Core sales, profit, and customer analytical model for enterprise reporting."

date_options:
  fiscal_year_start: april
  start_of_week: monday

# ==============================================================================
# 2. CONNECTION & EXTRACT (sources.yaml)
# ==============================================================================
connection:
  type: snowflake
  server: "acme-corp.snowflakecomputing.com"
  warehouse: "ANALYTICS_WH"
  database: "PROD_EDW"
  schema: "CORE_MARTS"
  username: "tableau_svc"
  initial_sql: "ALTER SESSION SET TIMEZONE = 'UTC';"

extract:
  enabled: true
  refresh:
    type: incremental
    increment_key: order_date

models:
  orders:
    type: source_table
    table_name: FACT_ORDERS
    schema: CORE_MARTS

  customers:
    type: source_table
    table_name: DIM_CUSTOMERS
    schema: CORE_MARTS

# ==============================================================================
# 3. LOGICAL TOPOLOGY & COLUMNS (semantics.yaml)
# ==============================================================================
tables:
  orders:
    model: orders
  customers:
    model: customers

relationships:
  - left_table: orders
    right_table: customers
    on_left: customer_id
    on_right: customer_id
    cardinality: many_to_one
    referential_integrity: some

columns:
  order_id:
    table: orders
    data_type: string
    folder: "Order Details"
  order_date:
    table: orders
    data_type: date
    folder: "Order Details"
  sales:
    table: orders
    data_type: real
    role: measure
    format: "$#,##0.00"
    folder: "Financials"
  profit:
    table: orders
    data_type: real
    role: measure
    format: "$#,##0.00"
    folder: "Financials"
  customer_id:
    table: customers
    data_type: string
    folder: "Customer Info"
  customer_name:
    table: customers
    data_type: string
    folder: "Customer Info"
  country:
    table: customers
    data_type: string
    geographic_role: country
    folder: "Geography"
  state:
    table: customers
    data_type: string
    geographic_role: state
    folder: "Geography"
  city:
    table: customers
    data_type: string
    geographic_role: city
    folder: "Geography"

# ==============================================================================
# 4. SEMANTIC LAYER (semantics.yaml)
# ==============================================================================

# Explicit folder display ordering in Tableau Data Pane
folders:
  - "Financials"
  - "Order Details"
  - "Customer Info"
  - "Geography"

# Drill-down Hierarchies
hierarchies:
  geography:
    label: "Customer Location"
    levels:
      - country
      - state
      - city

# Business Calculations & LODs
calculations:
  profit_ratio:
    formula: "SUM([profit]) / SUM([sales])"
    data_type: real
    role: measure
    format: "0.0%"
    folder: "Financials"
    label: "Profit Ratio"

  customer_lifetime_orders:
    formula: "{FIXED [customer_id] : COUNTD([order_id])}"
    data_type: integer
    role: measure
    folder: "Customer Info"
    label: "Customer Lifetime Orders"

# Global Interactive Parameters
parameters:
  target_profit_margin:
    data_type: real
    value: 0.15
    domain_type: range
    range:
      min: 0.05
      max: 0.50
      granularity: 0.01
    label: "Target Profit Margin"

# Sets (In/Out member evaluations)
sets:
  top_customers:
    field: customer_id
    formula: "SUM([sales]) > 10000"
    label: "High Value Customers"

# Groupings (Categorical bins)
groups:
  sales_territory:
    field: country
    groups:
      North America: ["United States", "Canada", "Mexico"]
      Europe: ["United Kingdom", "Germany", "France", "Spain"]
    label: "Sales Territory"

# Data Source & Security / RLS Filters
filters:
  active_records_only:
    field: order_date
    range:
      min: "2024-01-01"
```

---

## 3. Schema Reference by Section

See the **[YAML Schema Reference](schema/README.md)** or jump straight into either layer or any section:

| YAML Section(s) | Typical File | Reference Page |
| :--- | :--- | :--- |
| **Sources Overview** (`connections`, `extract`, `models`) | `sources.yaml` | [schema/sources.md](schema/sources.md) |
| `connections` / `connection` | `sources.yaml` | [schema/connection.md](schema/connection.md) |
| `extract` | `sources.yaml` | [schema/extract.md](schema/extract.md) |
| `models` | `sources.yaml` | [schema/models.md](schema/models.md) |
| **Semantics Overview** (`name`, `caption`, `version`, `date_options`, `folders`, ...) | `semantics.yaml` | [schema/semantics.md](schema/semantics.md) |
| `tables` | `semantics.yaml` | [schema/tables.md](schema/tables.md) |
| `relationships` | `semantics.yaml` | [schema/relationships.md](schema/relationships.md) |
| `columns` | `semantics.yaml` | [schema/columns.md](schema/columns.md) |
| `calculations` | `semantics.yaml` | [schema/calculations.md](schema/calculations.md) |
| `parameters` | `semantics.yaml` / `parameters.yaml` | [schema/parameters.md](schema/parameters.md) |
| `hierarchies` | `semantics.yaml` | [schema/hierarchies.md](schema/hierarchies.md) |
| `sets` | `semantics.yaml` | [schema/sets.md](schema/sets.md) |
| `groups` | `semantics.yaml` | [schema/groups.md](schema/groups.md) |
| `filters`, `extract.filters` | `semantics.yaml` / `sources.yaml` | [schema/filters.md](schema/filters.md) |

---

## 4. Validation Rules (`tac validate`)

| Rule ID | Enforcement |
| :--- | :--- |
| **Strict Schema** | Closed schema (`extra="forbid"`): rejects any unknown keys, invalid enums, or malformed structures out of the box (using `pydantic` v2 when installed via `pip install ".[schema]"` or `tac`'s built-in strict schema engine). |
| **`SEM-ID-000`** | All slugs (`connections`, `models`, `tables`, `columns`, `parameters`, `hierarchies`, `sets`, `groups`, `filters`) must match `^[a-zA-Z0-9_]+$`. |
| **`SEM-ID-001`** | Physical columns have unique top-level slugs, and column display names and calculation slugs share a flat namespace (override `label` on colliding remote names to disambiguate). |
| **`SEM-REL-001`** | Relationship `left_table` and `right_table` must exist in `tables` (or non-consumed `models`). |
| **`SEM-REL-002`** | Relationship `on_left` and `on_right` must reference declared columns (or valid row-level expressions). |
| **`SEM-EXT-001`** | Incremental extract refresh requires `increment_key` referencing a declared column. |
| **`SEM-FLD-001`** | When top-level `folders` is defined, every field's `folder` must be listed in `folders`. |
| **`SEM-REF-001`** | Hierarchy `levels` must be non-empty and reference declared fields. |
| **`SEM-HIE-001`** | Each field (column, calculation, group, or set) can appear at most once across all hierarchies. |
| **`SEM-REF-002`** | Sets and groups must target a declared `field`. |
| **`SEM-REF-003`** | Every `[field]` or `[Parameters].[param]` token in calculation, set, and filter formulas must reference a declared column, calculation, or parameter, with balanced `()`, `[]`, and `{}` delimiters. |
| **`SEM-FLT-001`** | At most one filter per `field`. |
| **`SEM-FLT-002`** | Filter `field` must reference a declared column or calculation. |
