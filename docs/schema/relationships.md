# Logical Relationships (`relationships`)

[← Back to Schema Index](./README.md) · [`semantics.yaml` Overview](./semantics.md) · [Data Sources Guide](../datasources.md)

`relationships:` defines Tableau 2020.2+ logical relationships ("noodles") between logical [`tables:`](./tables.md) inside `semantics.yaml`. Physical SQL joins belong in [`models:`](./models.md).

## `Relationship` Fields (`relationships[]`)

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `left_table` | `string` | Yes | — | Slug of left logical table. |
| `right_table` | `string` | Yes | — | Slug of right logical table. |
| `using` | `string` | No | `null` | Shorthand column slug when both sides relate on the same column. |
| `on_left` | `string` | Unless `using` is set | `null` | Left field slug or row-level expression. |
| `operator` | `ComparisonOperator` | No | `"="` | `=`, `!=`, `<`, `>`, `<=`, `>=`. |
| `on_right` | `string` | Unless `using` is set | `null` | Right field slug or row-level expression. |
| `cardinality` | `Cardinality` | No | `"many_to_one"` | `one_to_one`, `one_to_many`, `many_to_one`, `many_to_many` (also accepts hyphens like `many-to-one`). |
| `referential_integrity` | `ReferentialIntegrity` | No | `"some"` | `all` \| `some`. |

## Examples

```yaml
relationships:
  # Explicit left/right join keys
  - left_table: orders
    right_table: customers
    on_left: customer_id
    on_right: customer_id
    cardinality: many_to_one
    referential_integrity: some

  # Shorthand using: key
  - left_table: orders
    right_table: returns
    using: order_id
    cardinality: one_to_many
```
