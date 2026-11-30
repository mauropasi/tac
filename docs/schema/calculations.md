# Calculations (`calculations`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

## Fields (`calculations.<calc_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `formula` | `string` | Unless `bin` / `categorical-bin` | `null` | Tableau formula expression (row-level, aggregate, or LOD). Every `[field]` reference must resolve to a declared column, calculation, or parameter. |
| `data_type` | `DataType` | No | `"real"` | `string`, `integer`, `real`, `boolean`, `date`, `datetime`, `spatial` (accepts synonyms `int`, `float`, `number`, `bool`). |
| `role` | `Role` | No | Auto | Defaults to `measure` for numeric/boolean types (`real`, `integer`, `boolean`), `dimension` otherwise. |
| `type` | `VisualType` | No | Auto | `quantitative` (if `measure`) \| `nominal` (if `dimension`) \| `ordinal`. |
| `format` | `string` | No | `null` | Number or date display format string. |
| `folder` | `string` | No | `null` | Display folder name in the Data Pane. |
| `label` *(alias: `caption`)* | `string` | No | `null` | Human display caption in the Data Pane. |
| `description` | `string` | No | `null` | Documentation tooltip / comment. |
| `aggregation` | `Aggregation` | No | `null` | Default aggregation (`sum`, `avg`, `min`, `max`, `count`, `countd`, `median`, `attr`, `stdev`, `stdevp`, `var`, `varp`, `year`, `none`). |
| `geographic_role` | `GeographicRole` | No | `null` | Geographic role slug (`country`, `state`, `city`, `zip_code`, `postal_code`, `county`, `area_code`, `cbsa_msa`, `congressional_district`, `airport`, `latitude`, `longitude`). |
| `aliases` | `dict[int \| string, string]` | No | `{}` | Member aliases (maps raw value to display string). |
| `id` | `string` | No | `null` | Legacy Tableau internal ID (`[Calculation_...]`) for zero-break overwrites. |
| `class` | `CalculationClass` | No | `null` | `tableau` \| `bin` \| `categorical-bin`. |
| `column` | `string` | No | `null` | Source column for `bin` / `categorical-bin` calculations. |
| `new_bin` | `boolean` | No | `null` | Modern Tableau 10+ group usable in calculations. |
| `bins` | `dict[string, list[any]]` | No | `null` | Categorical bin groups. |
| `decimals` | `integer \| string` | No | `null` | Decimals for `bin` calculation. |
| `peg` | `integer \| string` | No | `null` | Peg for `bin` calculation. |
| `size_parameter` | `string` | No | `null` | Parameter reference for dynamic bin size. |
| `hidden` | `boolean` | No | `false` | Hide field from the Data Pane. |

## Examples

```yaml
calculations:
  # Standard aggregate measure
  profit_margin:
    label: Profit Margin
    formula: "SUM([profit]) / SUM([gross_revenue])"
    data_type: real
    role: measure
    aggregation: avg
    format: "0.0%"
    folder: Financials

  # LOD expression (dimension-like or measure)
  customer_first_order:
    label: Customer First Order Date
    formula: "{ FIXED [customer_id] : MIN([order_date]) }"
    data_type: date
    role: dimension
    folder: Cohorts

  # Numeric bin (dynamic bin size driven by a parameter)
  revenue_bin:
    label: Revenue Bin
    class: bin
    column: "[gross_revenue]"
    formula: "100"
    size_parameter: "[Parameters].[bin_size]"
    data_type: integer
    role: dimension
    type: ordinal
    decimals: 0
    peg: 0

  # Categorical bin (calculated group)
  region_tier:
    label: Region Tier
    class: categorical-bin
    column: "[region]"
    new_bin: true
    data_type: string
    role: dimension
    bins:
      Core: ["North America", "Europe"]
      Growth: ["APAC", "LATAM"]
```
