# Groups (`groups`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

## Fields (`groups.<group_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `field` *(alias: `source_field`)* | `string` | Yes | — | Target dimension slug. |
| `groups` | `dict[string, list[string \| int \| float \| bool]]` | Yes | — | Bucket name -> member values list. |
| `label` *(alias: `caption`)* | `string` | No | `null` | Group display caption. |
| `other` | `string` | No | `null` | Optional `'Other'` catch-all bucket name. |
| `geographic_role` | `GeographicRole` | No | `null` | Optional geographic role slug for grouped territories. |
| `description` | `string` | No | `null` | Documentation tooltip / comment. |
| `folder` | `string` | No | `null` | Display folder name in the Data Pane. |
| `hidden` | `boolean` | No | `false` | Hide field from the Data Pane. |
| `aliases` | `dict[int \| string, string]` | No | `{}` | Member aliases. |
| `id` | `string` | No | `null` | Underlying XML group identifier. |

## Example

```yaml
groups:
  market_tier:
    label: Market Tier
    field: country
    groups:
      "North America":
        - United States
        - Canada
        - Mexico
      "Europe":
        - United Kingdom
        - Germany
        - France
        - Spain
    other: Rest of World
```
