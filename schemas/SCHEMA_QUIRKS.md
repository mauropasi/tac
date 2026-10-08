# Tableau XML Schema Quirks & Runtime Divergence Registry

This registry documents known discrepancies between Salesforce's official published XML Schema Definitions (`tableau-document-schemas`) and the actual runtime behavior enforced by Tableau Desktop's Xerces-C++ XML parser.

---

## Quirk Index

| Quirk ID | Target Element / Attribute | Upstream XSD Claim | Tableau Desktop Reality | Compiler Invariant |
| :--- | :--- | :--- | :--- | :--- |
| **QUIRK-001** | `<explain-data>` | Present in `<workbook>` content model | **Rejected**: `Error Code D2E8DA72: element 'explain-data' is not allowed for content model` | **Never emit** `<explain-data>` at workbook root. |
| **QUIRK-002** | `object-id` on `<extract>` | Required attribute (`use="required"`) in 2026.2 XSD | **Rejected**: `Error Code D2E8DA72: attribute 'object-id' is not declared for element 'extract'` | Make `object-id` **optional**. Do not inject synthetic `object-id=""` on classic flat extracts. |
| **QUIRK-003** | `Parameters` Datasource Attributes | Optional / unspecified in generic `datasourceType` | **Rejected**: `No data source defined` if `hasconnection="false"` and `inline="true"` are missing | **Always emit** `hasconnection="false" inline="true"` on `<datasource name="Parameters">`. |
| **QUIRK-004** | `<metadata-records>` in `<connection>` | Optional in XSD sequence | Required for offline/packaged extract workbooks to resolve table and column types when live host is unreachable | **Always preserve** `<metadata-records>` under `<connection class="federated">`. |
| **QUIRK-005** | `<datasource-dependencies>` in `<view>` | Optional in XSD sequence | Required for Tableau Desktop to bind worksheet to datasource and resolve column instances (e.g. `[none:Period:qk]`) | **Always emit** `<datasources>` and `<datasource-dependencies>` inside worksheet `<view>`. |

---

## Detailed Quirk Entries

### QUIRK-001: `<explain-data>` in Workbook Content Model
* **Upstream Source**: `twb_2026.2.0.xsd`, `<Workbook-ExplainData-G>` in `<workbook>` sequence.
* **Error Encountered**:
  ```text
  Error Code: D2E8DA72
  Error(1555,81): no declaration found for element 'explain-data'
  Error(1558,12): element 'explain-data' is not allowed for content model '(document-format-change-manifest,repository-location?,preferences,style-theme?,style,local-data?,datasources?,datasource-relationships?,mapsources?,shared-views?,actions?,worksheets?,dashboards?,windows,thumbnails?,external?)'
  ```
* **Root Cause**: Salesforce's public XSD repository exported an internal forward-looking draft tag that is gated behind experimental feature flags and not accepted in standard release document models.
* **Resolution**: Strip `<explain-data>` from canonical output. In canonical XSD patch, relax `<xs:group ref="Workbook-ExplainData-G"/>` to `minOccurs="0"`.

---

### QUIRK-002: `object-id` Attribute on `<extract>`
* **Upstream Source**: `twb_2026.2.0.xsd`, `xs:attribute name="object-id" type="xs:string" use="required"`.
* **Error Encountered**:
  ```text
  Error Code: D2E8DA72
  Error(354,71): attribute 'object-id' is not declared for element 'extract'
  ```
* **Root Cause**: `object-id` was introduced for modern multi-table object-model extracts. Classic single-table extract containers reject this attribute.
* **Resolution**: Do not inject synthetic `object-id=""`. In canonical XSD patch, change `use="required"` to `use="optional"`.

---

### QUIRK-003: Parameters Datasource Missing Connection Flag
* **Upstream Source**: Generic `<datasource>` schema accepts child elements without requiring `hasconnection`.
* **Error Encountered**:
  ```text
  Errors occurred while trying to load the workbook.
  No data source defined
  ```
* **Root Cause**: If `<datasource name="Parameters">` lacks `hasconnection="false"` and `inline="true"`, Tableau Desktop's loader attempts to resolve a physical database driver/connection. Finding none, it aborts with "No data source defined".
* **Resolution**: In `packer.py`, always emit `hasconnection="false" inline="true"` and `<aliases enabled="yes" />` on the `Parameters` datasource.

---

### QUIRK-004: Missing Connection Metadata Records
* **Upstream Source**: `<metadata-records>` is optional under `<connection>`.
* **Symptom**: Packaged workbooks with bundled `.hyper` extracts fail to discover extract tables if the origin connection points to an unresolvable path (e.g. Windows `D:/...`).
* **Root Cause**: Tableau relies on `<metadata-records>` inside `<connection class="federated">` as the cached schema definition when the live connection is offline.
* **Resolution**: Parse and reconstruct `<metadata-records>` in `unpacker.py` and `packer.py`.

---

### QUIRK-005: Missing Datasource Dependencies in Worksheet Views
* **Upstream Source**: `<datasource-dependencies>` is optional in the XSD sequence for `<view>`.
* **Error Encountered**:
  ```text
  Field '[QualityMetricsDataHW (local copy) (local copy)].[none:Period:qk]' which is included for filtering does not exist.
  Field '[QualityMetricsDataHW (local copy) (local copy)].[none:Measure Name:nk]' which is included for filtering does not exist.
  ```
* **Root Cause**: Tableau Desktop requires `<datasources>` and `<datasource-dependencies>` inside `<table><view>` to resolve derived fields (column instances with derivations like `[none:...:qk]`, `[sum:...:qk]`).
* **Resolution**: Capture and re-emit `<datasources>`, `<datasource-dependencies>`, and `<slices>` inside worksheet `<view>` in exact XSD sequence.
