# Filters (`filters` and `extract.filters`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

Used in both root `filters:` (data source filters) and `extract.filters:` (extract filters). At most one filter may target any given `field` (`SEM-FLT-001`).

## 1. `RangeFilter` (Quantitative / Date Range)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `field` | `string` | Yes | — | Target field slug. |
| `range` | `FilterRange` | Yes | — | `min` and/or `max` inclusive bounds (`integer \| float \| string`; at least one required). |

## 2. `CategoricalFilter` (Member Include / Exclude)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `field` | `string` | Yes | — | Target column slug. |
| `behavior` | `"include" \| "exclude"` | No | `"include"` | Filter inclusion mode. |
| `values` | `list[string \| int \| float \| bool]` | Yes | — | Filtered member values. |
| `formula` | `string` | No | `null` | Optional accompanying boolean condition formula. |

## 3. `FormulaFilter` (Condition by Formula / RLS)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `field` | `string` | No | `null` | Optional target column slug. |
| `formula` | `string` | Yes | — | Boolean formula (e.g. `"ISMEMBEROF('Finance')"`). |

## Examples

```yaml
filters:
  # Quantitative / Date range
  recent_orders:
    field: order_date
    range:
      min: "2024-01-01"
      max: "2025-12-31"

  # Categorical inclusion
  included_regions:
    field: region
    behavior: include
    values: ["North America", "Europe"]

  # Categorical exclusion
  excluded_statuses:
    field: order_status
    behavior: exclude
    values: ["Cancelled", "Test"]

  # Boolean formula / Row-Level Security (RLS)
  finance_rls:
    formula: "ISMEMBEROF('Finance') OR [owner_email] = USERNAME()"
```
