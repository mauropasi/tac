# Hierarchies (`hierarchies`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

Each field (column, calculation, group, or set) may appear in at most one hierarchy and at most once within that hierarchy (`SEM-HIE-001`).

## Fields (`hierarchies.<hierarchy_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `label` *(alias: `caption`)* | `string` | No | `null` | Hierarchy display caption in the Data Pane. |
| `levels` *(alias: `fields`)* | `list[string]` | Yes (non-empty) | — | Ordered list of declared field slugs in drill-down sequence. |

## Examples

```yaml
hierarchies:
  geography_hierarchy:
    label: Geography
    levels:
      - country
      - state
      - city
      - postal_code

  product_hierarchy:
    caption: Product Drilldown
    fields:
      - category
      - sub_category
      - product_name
```
