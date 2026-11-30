# Physical Models (`models`)

[← Back to Schema Index](./README.md) · [`sources.yaml` Overview](./sources.md) · [Data Sources Guide](../datasources.md)

`models:` defines pure physical building blocks (`source_table`, `custom_sql`, `*_join`, `union`) keyed by model slug inside `sources.yaml`. Composable join and union models reference other model slugs like CTEs.

## `Model` Fields (`models.<model_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `type` | `source_table \| custom_sql \| inner_join \| left_join \| right_join \| full_join \| union` | No | `"source_table"` | Physical model type. |
| `connection` | `string` | If `len(connections) > 1` | `null` | Connection slug in `connections:` (for `source_table` and `custom_sql`). |
| `table_name` *(alias: `table`)* | `string` | For `source_table` | `null` | Remote database table name. |
| `schema` *(alias: `schema_name`)* | `string` | No | `null` | Remote database schema. |
| `query` | `string` | For `custom_sql` | `null` | SQL query text (may reference `<[Parameters].[slug]>`). |
| `left` | `string` | For `*_join` | `null` | Left model slug. |
| `right` | `string` | For `*_join` | `null` | Right model slug. |
| `using` | `string` | No | `null` | Shorthand when `on_left` and `on_right` share the same column slug. |
| `on_left` | `string` | No | `null` | Left join column or expression. |
| `operator` | `ComparisonOperator` | No | `"="` | `=`, `!=`, `<`, `>`, `<=`, `>=`. |
| `on_right` | `string` | No | `null` | Right join column or expression. |
| `models` | `list[string]` | For `union` | `[]` | List of model slugs to union. |

## Example

```yaml
models:
  orders_raw:
    type: source_table
    schema: CORE_MARTS
    table_name: FACT_ORDERS

  customers_raw:
    type: source_table
    schema: CORE_MARTS
    table: DIM_CUSTOMERS

  recent_returns:
    type: custom_sql
    query: |
      SELECT order_id, return_reason
      FROM CORE_MARTS.FACT_RETURNS
      WHERE return_date >= <[Parameters].[start_date]>

  orders_enriched:
    type: left_join
    left: orders_raw
    right: customers_raw
    using: customer_id

  all_events:
    type: union
    models: [events_2024, events_2025]
```
