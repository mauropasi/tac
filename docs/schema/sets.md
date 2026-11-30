# Sets (`sets`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

## Fields (`sets.<set_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `field` *(alias: `dimension`)* | `string` | Yes | — | Target dimension slug. |
| `label` *(alias: `caption`)* | `string` | No | `null` | Set display caption. |
| `formula` | `string` | Either `formula` or `members` | `null` | Boolean condition formula (e.g. `"SUM([sales]) > 10000"`). |
| `members` | `list[string \| int \| float \| bool]` | Either `formula` or `members` | `null` | Explicit member values included in the set. |
| `description` | `string` | No | `null` | Documentation tooltip / comment. |
| `folder` | `string` | No | `null` | Display folder name in the Data Pane. |
| `hidden` | `boolean` | No | `false` | Hide field from the Data Pane. |
| `aliases` | `dict[int \| string, string]` | No | `{}` | Member aliases (e.g. `In` / `Out`). |
| `id` | `string` | No | `null` | Underlying XML group identifier. |

## Examples

```yaml
sets:
  # Explicit member list (In / Out set)
  priority_regions:
    label: Priority Regions
    field: region
    members:
      - North America
      - Europe

  # Conditional formula set
  high_value_customers:
    label: High-Value Customers
    field: customer_id
    formula: "SUM([gross_revenue]) > 10000"
```
