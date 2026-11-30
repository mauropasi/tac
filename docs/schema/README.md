# YAML Schema Reference

[← Data Sources Guide](../datasources.md)

A Tableau Data Source specification splits cleanly into two layers (`sources.yaml` + `semantics.yaml`, or combined into a single `<name>.yaml` file):

1. **[`sources.md`](./sources.md)** (`sources.yaml`) — **Physical & Source Layer**: database/file connections, Hyper extract config, and composable physical models.
2. **[`semantics.md`](./semantics.md)** (`semantics.yaml`) — **Logical & Semantic Layer**: root identity, calendar/folder defaults, logical tables, relationships, physical column metadata, calculations, parameters, hierarchies, sets, groups, and filters.

---

## All Schema Pages

| Section | Layer / Typical File | Reference Page |
| :--- | :--- | :--- |
| **Sources Overview** (`connections`, `extract`, `models`) | `sources.yaml` | [`sources.md`](./sources.md) |
| `connections` / `connection` | `sources.yaml` | [`connection.md`](./connection.md) |
| `extract` | `sources.yaml` | [`extract.md`](./extract.md) |
| `models` | `sources.yaml` | [`models.md`](./models.md) |
| **Semantics Overview** (`name`, `caption`, `version`, `date_options`, `folders`, ...) | `semantics.yaml` | [`semantics.md`](./semantics.md) |
| `tables` | `semantics.yaml` | [`tables.md`](./tables.md) |
| `relationships` | `semantics.yaml` | [`relationships.md`](./relationships.md) |
| `columns` | `semantics.yaml` | [`columns.md`](./columns.md) |
| `calculations` | `semantics.yaml` | [`calculations.md`](./calculations.md) |
| `parameters` | `semantics.yaml` | [`parameters.md`](./parameters.md) |
| `hierarchies` | `semantics.yaml` | [`hierarchies.md`](./hierarchies.md) |
| `sets` | `semantics.yaml` | [`sets.md`](./sets.md) |
| `groups` | `semantics.yaml` | [`groups.md`](./groups.md) |
| `filters` (and `extract.filters`) | `semantics.yaml` / `sources.yaml` | [`filters.md`](./filters.md) |
