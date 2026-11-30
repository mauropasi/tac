# Connections (`connections` / `connection`)

[← Back to Schema Index](./README.md) · [Data Sources Guide](../datasources.md)

Use `connections:` (a mapping keyed by connection slug) for multi-connection data sources, or the shorthand `connection:` for a single connection (which normalizes to `connections.main`).

## Fields

| Key | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `type` | `ConnectorType` | Yes | — | Connector class (case-insensitive, supports synonyms below). |
| `server` | `string` | No | `null` | Host server address. |
| `port` | `integer` | No | `null` | Connection port. |
| `warehouse` | `string` | No | `null` | Compute warehouse (e.g. Snowflake). |
| `database` | `string` | No | `null` | Target database name or file path. |
| `schema` *(alias: `schema_name`)* | `string` | No | `null` | Target database schema. |
| `username` | `string` | No | `null` | Service username. |
| `filename` | `string` | No | `null` | Local or cloud file name. |
| `file_id` *(alias: `spreadsheet_id`)* | `string` | Conditional | `null` | Cloud provider file ID / spreadsheet ID (required for Google Drive / Google Sheets). |
| `sheet` *(aliases: `sheet_name`, `worksheet`)* | `string` | No | `null` | Worksheet / tab name for spreadsheet connectors. |
| `directory` | `string` | No | `null` | Local directory path. |
| `path` | `string` | No | `null` | File or resource path. |
| `authentication` | `AuthenticationMode` | No | `null` | `auth-none`, `username-password`, `oauth`, `sqlproxy`, `sspi`, `azure-ad`. |
| `initial_sql` | `string` | No | `null` | Session initialization SQL. |
| `custom_attributes` | `dict[string, any]` | No | `{}` | Extra vendor connection parameters. |

### `ConnectorType` Values & Accepted Synonyms
- `snowflake`
- `postgres` *(synonym: `postgresql`)*
- `bigquery`
- `mysql`
- `hyper`
- `excel-direct` *(synonym: `excel`)*
- `textscan` *(synonyms: `csv`, `text`, `flatfile`)*
- `googledrive` *(synonyms: `google-drive`, `google_drive`)*
- `google-sheets` *(synonyms: `googlesheets`, `google_sheets`, `cloudfile:googledrive-excel-direct`)*

## Examples

### Cloud Data Warehouse (Snowflake)
```yaml
connections:
  main:
    type: snowflake
    server: acme.snowflakecomputing.com
    warehouse: ANALYTICS_WH
    database: PROD_DW
    schema: CORE_MARTS
    username: tableau_svc
    authentication: oauth
    initial_sql: "ALTER SESSION SET QUERY_TAG = 'tableau_prod';"
```

### Multi-Connection (Snowflake + Google Sheets)
```yaml
connections:
  warehouse:
    type: snowflake
    server: acme.snowflakecomputing.com
    database: PROD_DW
  targets_sheet:
    type: google_sheets
    spreadsheet_id: 1AbCdEfGhIjKlMnOpQrStUvWxYz
    sheet: Targets
    authentication: oauth
```

### Relational Database (Postgres)
```yaml
connection:
  type: postgres
  server: db.internal.local
  port: 5432
  database: analytics
  schema: public
  username: bi_reader
  authentication: username-password
```

### Local CSV / Excel
```yaml
connection:
  type: csv
  directory: ./data
  filename: orders.csv
```

```yaml
connection:
  type: excel
  filename: sales_2025.xlsx
  sheet: Orders
```

### Google Sheets
```yaml
connection:
  type: google_sheets
  spreadsheet_id: 1AbCdEfGhIjKlMnOpQrStUvWxYz
  sheet_name: RawData
  authentication: oauth
```
