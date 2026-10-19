# Tableau as Code (`tac`) Data Source Schema Reference

This document defines the declarative YAML specification for Tableau Data Sources (`.tds` and `.tdsx`) compiled and decompiled by **`tac`**.

---

## 1. Directory Structure

A Tableau data source can be represented either as a single YAML document or as a modular directory:

### 1.1 Single-File Data Source Spec (`<slug>.yaml`)
For straightforward data sources, a single `.yaml` file contains the complete model:
```
my_datasource.yaml
```

### 1.2 Modular Data Source Directory (`<dir>/`)
When decompiled or organized modularly:
```
<output_dir>/
├── datasource.yaml                   # Connections, relations, columns, calculations, extracts
├── parameters.yaml                   # (Optional) Parameter definitions
└── assets/                           # (Optional, for .tdsx packaged archives)
    └── Data/Extracts/*.hyper         # Embedded Hyper extracts
```

---

## 2. Specification Schema

### 2.1 Top-Level Attributes
```yaml
name: "federated.0superstore"          # Internal Tableau connection identifier
caption: "Superstore Analytics"        # User-facing display name in Tableau
type: "tableau_datasource"             # Standalone datasource type indicator
version: "18.1"                        # Target Tableau XML version
inline: true                           # Standard modern Tableau datasource flag
```

### 2.2 Connection & Data Model (`connection`)
Specifies the underlying database endpoints, authentication, and physical/logical table structures:

```yaml
connection:
  class: "federated"                   # Standard modern Tableau federated connection
  authentication: "oauth"              # "oauth" | "sqlproxy" | "auth-none" | "username-password"
  server: "acme.snowflakecomputing.com"
  dbname: "FINANCE_DB"
  schema: "ANALYTICS"
  username: "dbt_user"
  
  # Column name mapping between physical relations and Tableau fields
  cols_map:
    "[customer_id]": "[fct_mrr].[customer_id]"
    "[arr_amount]": "[fct_mrr].[arr]"
    "[mrr_amount]": "[fct_mrr].[mrr]"

  # Named connection definitions (database endpoints, Hyper, Excel, Snowflake, Postgres)
  named_connections:
    - name: "snowflake.prod"
      caption: "Snowflake Prod"
      connection:
        class: "snowflake"
        server: "acme.snowflakecomputing.com"
        dbname: "FINANCE_DB"
        schema: "ANALYTICS"
        warehouse: "REPORTING_WH"

  # Physical / Logical relation structure (single table, joins, unions, or custom SQL)
  relation:
    name: "fct_mrr"
    type: "table"                      # "table" | "join" | "union" | "text"
    connection: "snowflake.prod"
    table: "[ANALYTICS].[fct_monthly_recurring_revenue]"
```

#### Physical Joins
When combining physical tables:
```yaml
relation:
  type: "join"
  join: "inner"                        # "inner" | "left" | "right" | "full"
  clause:
    expression:
      op: "="
      first: "[orders].[customer_id]"
      second: "[customers].[customer_id]"
  left:
    type: "table"
    name: "orders"
    table: "[PUBLIC].[orders]"
  right:
    type: "table"
    name: "customers"
    table: "[PUBLIC].[customers]"
```

---

### 2.3 Columns & Dimensions (`columns`)
Configures metadata, data types, visual roles, number/date formatting, and aliases:

```yaml
columns:
  - name: "[customer_id]"
    caption: "Customer ID"
    datatype: "string"                 # "string" | "integer" | "real" | "boolean" | "date" | "datetime"
    role: "dimension"                  # "dimension" | "measure"
    type: "nominal"                    # "nominal" | "quantitative" | "ordinal"
    
  - name: "[country]"
    caption: "Country"
    datatype: "string"
    role: "dimension"
    type: "nominal"
    semantic_role: "[Country].[Name]"  # Geographic role assignment
    
  - name: "[plan_tier]"
    caption: "Plan Tier"
    datatype: "string"
    role: "dimension"
    type: "nominal"
    aliases:
      ENT: "Enterprise Tier"
      SMB: "Small & Medium Business"
      
  - name: "[sales]"
    caption: "Sales"
    datatype: "real"
    role: "measure"
    type: "quantitative"
    aggregation: "Sum"                 # "Sum" | "Avg" | "Count" | "CountD" | "Min" | "Max"
    default_format: "c\"$\"#,##0;(\"$\"#,##0)" # Standard Tableau currency format string
```

---

### 2.4 Calculated Fields & Metrics (`calculations`)
Calculations define derived business logic. `tac` supports standard formulas, Level of Detail (LOD) expressions, and table calculations:

```yaml
calculations:
  - name: "[Calculation_ProfitRatio]"  # Internal Tableau formula identifier
    caption: "Profit Ratio"            # User-facing field name
    datatype: "real"
    role: "measure"
    type: "quantitative"
    default_format: "p0.0%"            # Percentage formatting
    formula: "SUM([profit]) / SUM([sales])"

  - name: "[Calculation_FixedCustSales]"
    caption: "Customer Lifetime Sales"
    datatype: "real"
    role: "measure"
    type: "quantitative"
    formula: "{FIXED [customer_id] : SUM([sales])}" # Level of Detail (LOD) expression
```

---

### 2.5 Folders (`folders`)
Organizes dimensions and measures into clean organizational folders in the Tableau Data pane:

```yaml
folders:
  "Sales & Margin":
    - "[sales]"
    - "[profit]"
    - "[Calculation_ProfitRatio]"
  "Customer & Geography":
    - "[customer_id]"
    - "[country]"
    - "[plan_tier]"
```

---

### 2.6 Parameters (`parameters` or `parameters.yaml`)
Parameters are global, user-modifiable inputs used in calculations and filters:

```yaml
parameters:
  - name: "[Parameter_TargetMultiplier]"
    caption: "Target Multiplier"
    datatype: "real"
    role: "measure"
    type: "quantitative"
    value: "1.15"                      # Current default value
    param_domain_type: "range"         # "all" | "list" | "range"
    range:
      min: "0.5"
      max: "2.0"
      step: "0.05"

  - name: "[Parameter_SelectedRegion]"
    caption: "Select Region"
    datatype: "string"
    role: "dimension"
    type: "nominal"
    value: "\"North America\""
    param_domain_type: "list"
    allowable_values:
      - "\"North America\""
      - "\"EMEA\""
      - "\"APAC\""
      - "\"LATAM\""
```

---

### 2.7 Extracts (`extract`)
For packaged data sources (`.tdsx`), the extract element specifies the embedded Hyper file:

```yaml
extract:
  connection:
    class: "hyper"
    dbname: "Data/Extracts/federated_superstore.hyper"
```

---

## 3. Compilation & Validation Guarantees

Every compiled `.tds` and `.tdsx` generated by `tac` satisfies:
1. **Desktop Compatibility**: 100% compliant with modern Tableau XML architecture (2020.2 - 2026.2+).
2. **Idempotent Round-Trip**: Decompiling a compiled `.tds` yields an identical YAML specification (`diff -u cycle_1 cycle_2 == 0`).
3. **Deterministic Output**: XML elements, attribute order, and metadata records are deterministically normalized to eliminate noisy Git diffs.
