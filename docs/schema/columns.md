# Columns (`columns`)

[← Back to Schema Index](./README.md) · [`semantics.yaml` Overview](./semantics.md) · [Data Sources Guide](../datasources.md)

`columns:` declares physical warehouse columns in a flat top-level mapping keyed by column slug (`columns.<column_slug>`) inside `semantics.yaml`. Column slugs are globally unique across the data source (`SEM-ID-001`).

> [!NOTE]
> `Column` and [`Calculation`](./calculations.md) share the same Data Pane formatting and display fields (`label`, `id`, `description`, `folder`, `aggregation`, `format`, `geographic_role`, `aliases`, `hidden`), though `Column` requires `data_type` and defaults `role` to `"dimension"`.

## `Column` Fields (`columns.<column_slug>`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `table` | `string` | If `len(tables) > 1` | Single table slug | Logical table slug in `tables:` that owns this column. Optional when only 1 table exists; required when multiple tables exist. |
| `data_type` | `DataType` | Yes | — | `string`, `integer` (`int`), `real` (`float`, `number`), `boolean` (`bool`), `date`, `datetime`, `spatial`. |
| `role` | `Role` | No | `"dimension"` | `dimension` \| `measure`. |
| `type` | `VisualType` | No | Auto | `quantitative` (if `measure`), `nominal` (if `dimension`), or `ordinal`. |
| `remote_name` | `string` | No | `<column_slug>` | Remote warehouse column name (set when renaming or disambiguating identical DB column names across tables). |
| `label` *(alias: `caption`)* | `string` | No | `null` | Human display caption in the Data Pane. |
| `id` | `string` | No | `null` | Underlying Tableau field name / ID (for disambiguated columns). |
| `description` | `string` | No | `null` | Documentation tooltip / comment. |
| `folder` | `string` | No | `null` | Display folder name in the Data Pane. |
| `aggregation` | `Aggregation` | No | `null` | `sum`, `avg`, `min`, `max`, `count`, `countd`, `median`, `attr`, `stdev`, `stdevp`, `var`, `varp`, `year`, `none`. |
| `format` | `string` | No | `null` | Number or date display format string. |
| `geographic_role` | `GeographicRole` | No | `null` | `country`, `state`, `city`, `zip_code`, `postal_code`, `county`, `area_code`, `cbsa_msa`, `congressional_district`, `airport`, `latitude`, `longitude`. |
| `aliases` | `dict[int \| string, string]` | No | `{}` | Member aliases (raw DB value -> display string). |
| `hidden` | `boolean` | No | `false` | Hide field from the Data Pane. |

## Example

```yaml
columns:
  order_id:
    table: orders
    data_type: string
    role: dimension
    aggregation: countd
    folder: Identifiers

  priority_code:
    table: orders
    data_type: int
    role: dimension
    type: ordinal
    aliases:
      1: Low
      2: Medium
      3: High
    folder: Operations

  gross_revenue:
    table: orders
    data_type: real
    role: measure
    aggregation: sum
    format: "$#,##0.00"
    description: "Gross order revenue before discounts."
    folder: Financials

  row_hash:
    table: orders
    data_type: string
    hidden: true

  postal_code:
    table: customers
    data_type: string
    role: dimension
    geographic_role: zip_code
    folder: Geography
```
