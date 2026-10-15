# Tableau Unpacker YAML Format Specification

This document defines the complete schema of the modular YAML format produced and compiled by **`tabpack`** (`Tableau Unpacker`).

---

## 1. Directory Structure

### 1.1 Tableau Workbook (`.twb` / `.twbx`)
When a workbook is unpacked, it is deconstructed into a modular directory tree:

```
<output_dir>/
├── workbook.yaml                     # Global metadata, versioning, feature flags, preferences
├── datasources/
│   ├── <datasource_slug_1>.yaml     # Connections, tables/relations, joins, columns, calculations
│   ├── <datasource_slug_2>.yaml
│   └── parameters.yaml               # Workbook parameters (domain types, ranges, allowable values)
├── worksheets/
│   ├── <worksheet_slug_1>.yaml       # Mark type, shelves (rows/cols), encodings, filters
│   └── <worksheet_slug_2>.yaml
├── dashboards/                       # (Optional, omitted if workbook has no dashboards)
│   ├── <dashboard_slug_1>.yaml       # Canvas sizes, nested layout containers, zones, coordinates
│   └── <dashboard_slug_2>.yaml
└── assets/                           # (Optional, present for .twbx packaged workbooks)
    ├── Data/Extracts/*.hyper         # Embedded Hyper extracts
    └── Image/*.png                   # Custom background images and dashboard assets
```

### 1.2 Standalone Tableau Datasource (`.tds` / `.tdsx`)
When a standalone datasource file is unpacked:

```
<output_dir>/
├── datasource.yaml                   # Complete datasource specification
└── assets/                           # (Optional, present for .tdsx packaged extracts)
    └── Data/Extracts/*.hyper
```

---

## 2. File Specifications

### 2.1 `workbook.yaml`
Stores global workbook attributes, format change manifests, and global preferences:

```yaml
type: tableau_workbook                 # [Required] Always "tableau_workbook"
version: "18.1"                        # [Required] Tableau XML format version
source_build: "2026.2.0 (20262.26.0101.0000)" # [Required by 2026 schema] Desktop build identifier
source_platform: mac                   # [Optional] "mac" | "win"
original_version: "18.1"               # [Optional] First version workbook was saved in
xml_base: "http://..."                 # [Optional] XML base URL if published
change_manifest:                       # [Optional] List of Tableau feature-flag manifests
  - SheetIdentifierTracking
  - WindowsPersistSimpleIdentifiers
preferences:                           # [Optional] Global color palettes and styling preferences
  attrib: {}
  tag: preferences
```

---

### 2.2 `datasources/<slug>.yaml` & `datasource.yaml`
Specifies data connections, physical/logical data models, column metadata, and calculated fields:

```yaml
name: "federated.0superstore"          # Internal Tableau identifier
caption: "Superstore Analytics"        # User-facing display name
formatted_name: "Superstore Analytics" # Formatted caption
type: "tableau_datasource"             # Present on standalone .tds
version: "18.1"
inline: true

# 1. Connection & Data Model
connection:
  class: "federated"                   # "federated" (standard modern Tableau connection)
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
    
    # Joins (when type: "join")
    # join: "inner" | "left" | "right" | "full"
    # clause:
    #   expression:
    #     op: "="
    #     first: "[table1].[id]"
    #     second: "[table2].[id]"

# 2. Calculated Fields & Measures
calculations:
  - name: "[Calculation_ArrRatio]"     # Tableau formula identifier
    caption: "ARR to MRR Ratio"        # User-facing field name
    datatype: "real"                   # "real" | "integer" | "string" | "boolean" | "date" | "datetime"
    role: "measure"                    # "measure" | "dimension"
    type: "quantitative"               # "quantitative" | "nominal" | "ordinal"
    formula: "SUM([arr_amount]) / SUM([mrr_amount])"

# 3. Columns & Dimensions (Metadata, aliases, formatting)
columns:
  - name: "[customer_id]"
    caption: "Customer ID"
    datatype: "string"
    role: "dimension"
    type: "nominal"
  - name: "[plan_tier]"
    caption: "Plan Tier"
    datatype: "string"
    role: "dimension"
    type: "nominal"
    aliases:
      ENT: "Enterprise Tier"
      SMB: "Small & Medium Business"

# 4. Extract Definitions (Optional, for Hyper extracts)
extract:
  connection:
    class: "hyper"
    dbname: "Data/Extracts/federated_superstore.hyper"
```

---

### 2.3 `datasources/parameters.yaml`
Consolidates all workbook parameters into a dedicated spec:

```yaml
parameters:
  - name: "[Parameter_Growth]"
    caption: "Growth Target"
    datatype: "real"                   # "real" | "integer" | "string" | "boolean" | "date"
    role: "measure"
    type: "quantitative"
    value: "1.15"                      # Current parameter value
    param_domain_type: "range"         # "all" | "list" | "range"
    range:
      min: "0.5"
      max: "2.0"
      step: "0.05"
      
  - name: "[Parameter_Region]"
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

### 2.4 `worksheets/<slug>.yaml`
Encapsulates individual worksheet visual specifications:

```yaml
name: "Sales by Region"
simple_id: "{55acab61-83be-5016-89f1-117e4ee1c822}" # Canonical RFC 4122 UUID

# Mark type & visual shelves
mark: "bar"                            # "bar" | "line" | "circle" | "square" | "area" | "pie" | "automatic" | etc.
rows: "[federated.0superstore].[sum:sales:qk]"
cols: "[federated.0superstore].[none:region:nk]"

# Encoding channels
encodings:
  color: "[federated.0superstore].[region]"
  tooltip: "[federated.0superstore].[sales]"
  size: "[federated.0superstore].[sum:profit:qk]"

# Worksheet filters
filters:
  - class: "categorical"               # "categorical" | "quantitative" | "relative-date"
    column: "[federated.0superstore].[region]"
    function: "member"
    member: "North America"
```

---

### 2.5 `dashboards/<slug>.yaml`
Preserves dashboard dimensions and hierarchical container layout trees:

```yaml
name: "Executive Summary"
simple_id: "{a8f3b201-9231-41b9-8bc4-1a329de41208}" # Canonical RFC 4122 UUID

# Canvas sizing
size:
  sizing-mode: "fixed"                 # "fixed" | "automatic" | "range"
  maxwidth: "1200"
  maxheight: "800"
  minwidth: "1200"
  minheight: "800"

# Layout Container Hierarchy
layout:
  type: "layout-basic"                 # Root canvas container
  children:
    - type: "layout-flow"              # Flow container
      param: "vert"                    # "vert" (vertical) | "horiz" (horizontal)
      children:
        # Text Header Zone
        - type: "text"
          text: "Executive Performance Summary"
          x: "0"
          y: "0"
          w: "100000"                  # Standard Tableau coordinate space (0 - 100,000)
          h: "12000"
        
        # Horizontal Split with Worksheets
        - type: "layout-flow"
          param: "horiz"
          children:
            - type: "widget"
              name: "Sales by Region"
              x: "0"
              y: "12000"
              w: "50000"
              h: "88000"
            - type: "widget"
              name: "Profit Overview"
              x: "50000"
              y: "12000"
              w: "50000"
              h: "88000"
```

---

## 3. Schema Conformance Guarantees

Every recompiled `.twb` satisfies two strict invariant layers:
1. **Official Salesforce/Tableau XSD Validation**:
   - Recompiled XML validates with **0 errors** against both `twb_2026.1.0.xsd` and `twb_2026.2.0.xsd` via `/usr/bin/xmllint`.
2. **Byte-for-Byte Round-Trip Idempotence**:
   - Re-unpacking a recompiled workbook produces identical YAML specifications across all files (`diff -r cycle_1 cycle_2 == 0`).
