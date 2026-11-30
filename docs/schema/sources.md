# `sources.yaml` — Physical & Source Layer

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

`sources.yaml` owns the physical warehouse connections, Hyper extract settings, and composable physical models (`source_table`, `custom_sql`, `*_join`, `union`).

## Top-Level Keys

| Key | Type | Required | Default | Description | Reference |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `connections` *(or `connection`)* | `dict[string, Connection]` | Yes | — | Named database or file connections (`connection:` shorthand normalizes to `connections.main`). | [`connection.md`](./connection.md) |
| `extract` | `Extract` | No | `null` | Hyper extract mechanics, refresh strategy, sampling, and extract filters. | [`extract.md`](./extract.md) |
| `models` | `dict[string, Model]` | Yes | — | Composable physical building blocks (`source_table`, `custom_sql`, `*_join`, `union`). | [`models.md`](./models.md) |

## Example `sources.yaml`

```yaml
connections:
  main:
    type: snowflake
    server: acme-corp.snowflakecomputing.com
    warehouse: ANALYTICS_WH
    database: PROD_EDW
    schema: CORE_MARTS
    username: tableau_svc

extract:
  enabled: true
  refresh:
    type: incremental
    increment_key: order_date

models:
  orders:
    type: source_table
    schema: CORE_MARTS
    table_name: FACT_ORDERS

  customers:
    type: source_table
    schema: CORE_MARTS
    table_name: DIM_CUSTOMERS
```
