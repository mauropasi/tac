# Logical Tables (`tables`)

[← Back to Schema Index](./README.md) · [`semantics.yaml` Overview](./semantics.md) · [Data Sources Guide](../datasources.md)

`tables:` binds Tableau-facing logical tables in `semantics.yaml` to physical root models in `models:`. Physical column metadata lives separately under top-level [`columns:`](./columns.md).

## `Table` Fields (`tables.<table_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `model` | `string` | No | `<table_slug>` | Slug of the physical model in `models:`. |
| `label` *(alias: `caption`)* | `string` | No | `null` | Display label in the Tableau Data Pane. |
| `id` | `string` | No | `null` | Underlying Tableau object ID in `<object-graph>`. |

## Examples

### Binding to Physical Models
```yaml
tables:
  orders:
    model: orders_enriched
    label: Orders
  customers:
    model: dim_customers
    label: Customers
```

### Minimal Shorthand
When `table_slug` matches the model slug in `models:` and no custom `label` or `id` is needed, a table entry can be empty:
```yaml
tables:
  orders:
  customers:
```
