# Extract (`extract`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

## `Extract` Fields

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `enabled` | `boolean` | No | `true` | Enable Hyper extract mode (`true`) vs live query (`false`). |
| `storage` | `"logical" \| "physical"` | No | `"logical"` | Logical tables (default) vs physical tables (legacy multi-table joins). |
| `database` | `string` | No | `null` | Relative path to packaged `.hyper` extract file. |
| `refresh` | `ExtractRefresh` | No | `null` | Full vs incremental refresh strategy. |
| `units` | `"records" \| "percent"` | No | `null` | Sampling units. |
| `count` | `integer` | No | `null` | Sample row count or percentage when `units` is set. |
| `filters` | `dict[string, FilterItem]` | No | `{}` | Extract-level filters applied when building the `.hyper` snapshot (see [`filters.md`](./filters.md)). |

## `ExtractRefresh` Fields (`extract.refresh`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `type` | `"full" \| "incremental"` | No | `"full"` | Refresh strategy. |
| `increment_key` | `string` | Conditional | `null` | Required when `type: incremental`. Must reference a declared column slug. |

## Examples

### Live Connection (Extract Disabled)
```yaml
extract:
  enabled: false
```

### Incremental Extract with Physical Storage, Sampling, and Extract Filters
```yaml
extract:
  enabled: true
  storage: physical
  database: Data/Extracts/orders.hyper
  refresh:
    type: incremental
    increment_key: updated_at
  units: records
  count: 50000
  filters:
    recent_years:
      field: order_date
      range:
        min: "2024-01-01"
    active_regions:
      field: region
      behavior: include
      values: ["North America", "Europe"]
```
