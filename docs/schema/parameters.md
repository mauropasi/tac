# Parameters (`parameters`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

## `Parameter` Fields (`parameters.<param_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `data_type` | `DataType` | Yes | — | `string`, `integer`, `real`, `boolean`, `date`, `datetime`, `spatial` (accepts synonyms `int`, `float`, `number`, `bool`). |
| `value` *(alias: `default`)* | `any` | Yes | — | Current / default parameter value. |
| `domain_type` | `ParameterDomainType` | No | `null` | `all` \| `any` \| `range` \| `list`. |
| `range` | `ParameterRange` | No | `null` | Allowable numeric or date range (`min`, `max`, `granularity` / `step`). |
| `allowable_values` *(aliases: `values`, `options`)* | `list[any]` | No | `null` | Allowable list of discrete values (for `domain_type: list`). |
| `aliases` | `dict[int \| string, string]` | No | `null` | Display aliases for parameter values. |
| `formula` | `string` | No | `null` | Optional parameter formula expression. |
| `format` | `string` | No | `null` | Number or date display format string. |
| `label` *(alias: `caption`)* | `string` | No | `null` | UI display caption. |
| `description` | `string` | No | `null` | Documentation tooltip. |
| `id` | `string` | No | `null` | Underlying XML parameter identifier. |

## `ParameterRange` Fields (`parameters.<param_slug>.range`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `min` | `integer \| float \| string` | At least one of `min`/`max` | `null` | Minimum allowable value. |
| `max` | `integer \| float \| string` | At least one of `min`/`max` | `null` | Maximum allowable value. |
| `granularity` *(alias: `step`)* | `integer \| float \| string` | No | `null` | Step size / granularity between values. |

## Examples

```yaml
parameters:
  # Open / free-form parameter
  search_term:
    label: Search Keyword
    data_type: string
    value: ""
    domain_type: all

  # Numeric range parameter
  target_margin:
    label: Target Profit Margin
    data_type: real
    value: 0.15
    domain_type: range
    format: "0.0%"
    range:
      min: 0.05
      max: 0.50
      granularity: 0.01

  # Discrete list with display aliases
  currency_unit:
    label: Display Scale
    data_type: integer
    value: 1
    domain_type: list
    allowable_values: [1, 1000, 1000000]
    aliases:
      1: Actuals
      1000: Thousands (K)
      1000000: Millions (M)
```
