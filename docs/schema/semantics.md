# `semantics.yaml` — Logical & Semantic Layer

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

`semantics.yaml` owns the published identity, calendar and folder ordering, logical table bindings, relationships, physical column metadata, and all calculated/semantic constructs.

## Root Identity, Calendar & Folder Keys

These top-level keys live directly in `semantics.yaml` (or at the root of a single-file spec) and do not need separate pages:

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `name` | `string` | Yes | — | Clean snake_case identifier / slug for the data source. |
| `id` | `string` | No | `null` | Underlying XML `name` or connection identifier. |
| `caption` *(alias: `label`)* | `string` | No | `null` | Human display caption in Tableau Desktop/Cloud. |
| `version` | `string` | No | `"18.1"` | Target Tableau XML engine version. |
| `description` | `string` | No | `null` | Documentation description for the analytical model. |
| `folders` | `list[string]` | No | `[]` | Explicit folder display ordering in the Data Pane. When present, every field's `folder` must appear in this list (`SEM-FLD-001`). |
| `date_options.fiscal_year_start` | `FiscalMonth` | No | `null` | Starting month of fiscal year: `january`, `february`, `march`, `april`, `may`, `june`, `july`, `august`, `september`, `october`, `november`, `december`. |
| `date_options.start_of_week` | `WeekDay` | No | `null` | First day of week: `sunday`, `monday`, `tuesday`, `wednesday`, `thursday`, `friday`, `saturday`. |

## Section Pages

| Key | Type | Required | Default | Reference |
| :--- | :--- | :--- | :--- | :--- |
| `tables` | `dict[string, Table]` | No | `{}` | [`tables.md`](./tables.md) — Logical table bindings (`model:`, `label:`, `id:`) |
| `relationships` | `list[Relationship]` | No | `[]` | [`relationships.md`](./relationships.md) — Logical relationship noodles between tables |
| `columns` | `dict[string, Column]` | No | `{}` | [`columns.md`](./columns.md) — Physical column definitions keyed by column slug (with optional/multi-table `table:` attribute) |
| `calculations` | `dict[string, Calculation]` | No | `{}` | [`calculations.md`](./calculations.md) — Calculated fields, LODs, and bins |
| `parameters` | `dict[string, Parameter]` | No | `{}` | [`parameters.md`](./parameters.md) — Global interactive parameters |
| `hierarchies` | `dict[string, Hierarchy]` | No | `{}` | [`hierarchies.md`](./hierarchies.md) — Drill-down hierarchies |
| `sets` | `dict[string, Set]` | No | `{}` | [`sets.md`](./sets.md) — Member and conditional formula sets |
| `groups` | `dict[string, Group]` | No | `{}` | [`groups.md`](./groups.md) — Categorical value buckets |
| `filters` | `dict[string, FilterItem]` | No | `{}` | [`filters.md`](./filters.md) — Data source and Row-Level Security (RLS) filters |

## Example `semantics.yaml`

```yaml
name: retail_sales_analytics
caption: Snowflake Revenue Model
version: "18.1"
description: "Core sales, profit, and customer analytical model."

date_options:
  fiscal_year_start: april
  start_of_week: monday

tables:
  orders:
    model: orders
  customers:
    model: customers

relationships:
  - left_table: orders
    right_table: customers
    using: customer_id
    cardinality: many_to_one

columns:
  order_id:
    table: orders
    data_type: string
    folder: Order Details
  order_date:
    table: orders
    data_type: date
    folder: Order Details
  sales:
    table: orders
    data_type: real
    role: measure
    format: "$#,##0.00"
    folder: Financials
  customer_id:
    table: customers
    data_type: string
    folder: Customer Info

folders:
  - Financials
  - Order Details
  - Customer Info

calculations:
  orders_count:
    formula: "COUNTD([order_id])"
    data_type: integer
    role: measure
    folder: Financials
```
