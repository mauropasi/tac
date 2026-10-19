# Deep Dive: Tableau Workbook & Datasource Schema Architecture

## 1. File Formats Overview

Tableau uses four primary file extensions:

| Extension | Format Type | Description |
| :--- | :--- | :--- |
| **`.twb`** | XML (Plain text) | Tableau Workbook. Contains XML definitions for data connections, metadata, calculated fields, worksheets, dashboard layouts, and embedded thumbnails. |
| **`.twbx`** | ZIP Archive | Tableau Packaged Workbook. Standard ZIP file containing a `.twb` file plus local assets (e.g. `Data/*.hyper`, `Data/*.csv`, custom shapes, images). |
| **`.tds`** | XML (Plain text) | Tableau Data Source. An isolated XML file defining data connections, table joins/relations, custom SQL, and field metadata (calculations, folders, aliases). |
| **`.tdsx`** | ZIP Archive | Tableau Packaged Data Source. A ZIP archive containing a `.tds` file plus the underlying extract data (`.hyper`). |

---

## 2. Tableau XML Anatomy (`.twb` and `.tds`)

### 2.1 The Root Element and Manifest
A `.twb` document starts with the `<workbook>` root tag:

```xml
<workbook 
  xmlns:user="http://www.tableausoftware.com/xml/user"
  source-build="2024.1.0 (20241.24.0208.0337)"
  source-platform="mac"
  version="18.1"
  xml:base="http://localhost">
  
  <document-format-change-manifest>
    <SheetIdentifierTracking />
    <WindowsPersistSimpleIdentifiers />
  </document-format-change-manifest>
  ...
</workbook>
```

- **`version`**: Tableau internal document schema version (e.g., `18.1` for Tableau 2020+, `26.1` for 2026).
- **`<document-format-change-manifest>`**: Capability tags signaling which features (e.g., animations, physical/logical data models, modern dashboard zone types) are enabled.

---

### 2.2 The Datasources Hierarchy (`<datasources>`)
Datasources define how Tableau connects to data and how fields are modeled.

```xml
<datasources>
  <datasource formatted-name="Federated Sales" inline="true" name="federated.0a1b2c3d">
    <connection class="federated">
      <named-connections>
        <named-connection caption="PostgreSQL Warehouse" name="postgres.1x2y3z">
          <connection class="postgres" dbname="analytics" server="db.internal" username="bi_reader" />
        </named-connection>
      </named-connections>
      <relation connection="postgres.1x2y3z" name="orders" table="[public].[orders]" type="table" />
      <cols>
        <map key="[order_id]" value="[orders].[order_id]" />
        <map key="[sales_amount]" value="[orders].[sales]" />
      </cols>
    </connection>

    <!-- Custom Calculated Field -->
    <column caption="Profit Margin" datatype="real" name="[Calculation_987654]" role="measure" type="quantitative">
      <calculation class="tableau" formula="SUM([Profit]) / SUM([Sales])" />
    </column>

    <!-- Dimension with Aliases -->
    <column caption="Region Code" datatype="string" name="[Region]" role="dimension" type="nominal">
      <aliases>
        <alias key="&quot;NA&quot;" value="North America" />
      </aliases>
    </column>
  </datasource>

  <!-- Parameters are defined in a special datasource named 'Parameters' -->
  <datasource name="Parameters" role="parameter">
    <column caption="Target Multiplier" datatype="real" name="[Parameter 1]" param-domain-type="range" role="measure" type="quantitative" value="1.15">
      <range max="2.0" min="0.5" step="0.05" />
    </column>
  </datasource>
</datasources>
```

#### Key Elements:
1. **`<connection class="federated">`**: In modern Tableau, all connections are wrapped in a federated connection layer.
2. **`<relation>`**: Represents either a database table, a custom SQL query (`type="text"`), or a tree of relations (logical and physical models).
3. **`<column>`**: Defines data types (`string`, `integer`, `real`, `date`, `datetime`, `boolean`), roles (`dimension`, `measure`), and formulas (`<calculation formula="...">`).
4. **`name="Parameters"`**: Parameter controls are stored as columns within this dedicated datasource.

---

### 2.3 The Worksheets Hierarchy (`<worksheets>`)
Each visualization sheet is a `<worksheet>` element:

```xml
<worksheets>
  <worksheet name="Sales by Region">
    <table>
      <view>
        <datasources>
          <datasource name="federated.0a1b2c3d" />
        </datasources>
        <datasource-dependencies datasource="federated.0a1b2c3d">
          <column name="[Region]" role="dimension" type="nominal" />
          <column name="[Calculation_987654]" role="measure" type="quantitative" />
        </datasource-dependencies>
        <filter class="categorical" column="[federated.0a1b2c3d].[Region]">
          <groupfilter function="member" member="&quot;North America&quot;" />
        </filter>
      </view>
      <panes>
        <pane id="0">
          <mark class="bar" />
          <encodings>
            <color column="[federated.0a1b2c3d].[Region]" />
            <tooltip column="[federated.0a1b2c3d].[Calculation_987654]" />
          </encodings>
        </pane>
      </panes>
      <rows>[federated.0a1b2c3d].[sum:Calculation_987654:qk]</rows>
      <cols>[federated.0a1b2c3d].[none:Region:nk]</cols>
    </table>
  </worksheet>
</worksheets>
```

#### Key Visual Concepts:
- **`rows` / `cols`**: The shelf expressions that define the visualization grid. Shelf tokens use a notation encoding aggregation and data type (e.g. `sum:...:qk` = Quantitative Continuous Measure; `none:...:nk` = Nominal Discrete Dimension).
- **`panes` / `mark`**: Visual mark type (`bar`, `line`, `circle`, `square`, `pie`, `shape`, `text`, `automatic`).
- **`encodings`**: Visual channels mapped to fields (`color`, `size`, `text`, `shape`, `detail`, `tooltip`).
- **`filter`**: Filtering rules (categorical inclusion/exclusion, quantitative ranges, relative date filters).

---

### 2.4 The Dashboards Hierarchy (`<dashboards>`)
Dashboards combine worksheets and objects in a layout tree:

```xml
<dashboards>
  <dashboard name="Executive Overview">
    <size maxheight="900" maxwidth="1400" minheight="900" minwidth="1400" sizing-mode="fixed" />
    <zones>
      <zone id="1" type-v2="layout-basic">
        <zone id="2" type-v2="layout-flow" param="vert">
          <zone id="3" type-v2="text">
            <formatted-text>
              <run fontcolor="#333333" fontsize="16">Executive Dashboard</run>
            </formatted-text>
          </zone>
          <zone id="4" type-v2="layout-flow" param="horiz">
            <zone id="5" name="Sales by Region" type-v2="widget" />
            <zone id="6" name="Monthly Trends" type-v2="widget" />
          </zone>
        </zone>
      </zone>
    </zones>
  </dashboard>
</dashboards>
```

#### Key Layout Concepts:
- **`zones`**: A recursive tree of layout containers. Containers can be vertical (`param="vert"`), horizontal (`param="horiz"`), or floating.
- **Leaf zones**: Objects referencing worksheets (`name="Sales by Region"`), text boxes, blank spacers, images, web pages, or filter widgets.

---

### 2.5 The Non-Functional Noise: Why Git Diffs Break

When reviewing Tableau commits in Git, 95% of the changes are usually non-functional noise:

1. **`<thumbnails>` (Binary Blobs)**:
   ```xml
   <thumbnails>
     <thumbnail height="144" name="Sales by Region" width="192">
       iVBORw0KGgoAAAANSUhEUgAAAMAAAACQCAYAAABz5r7nAAAgAElEQVR4nO2deXx... [1,500 lines of base64]
     </thumbnail>
   </thumbnails>
   ```
   Every time a workbook is saved, Tableau captures raster screenshots of all worksheets and base64 encodes them. A 1-pixel change generates thousands of lines of noisy diff.
   *Resolution*: Thumbnails are entirely optional for workbook loading. When stripped, Tableau opens normally and regenerates them seamlessly upon save or server publishing.

2. **`<windows>` (Transient UI State)**:
   ```xml
   <windows>
     <window class="dashboard" maximized="true" name="Executive Overview">
       <viewpoints />
       <active id="5" />
     </window>
     <window class="worksheet" name="Sales by Region">
       <cards>
         <edge name="left">
           <strip size="160">
             <card type="pages" />
             <card type="filters" />
           </strip>
         </edge>
       </cards>
     </window>
   </windows>
   ```
   Tracks window zoom level, cursor focus, active tab, and card panel sizes. Changing monitor DPI or closing a toolbar triggers diff churn.
   *Resolution*: Normalizing or generating clean baseline window state eliminates churn while preserving tab navigation.

3. **Zone ID Renumbering (`<zone id="N">`)**:
   Adding or removing an element from a dashboard triggers an auto-incrementing renumbering of container IDs across the XML tree.
   *Resolution*: Use deterministic zone paths or hierarchical container keys (e.g. `root.vbox.header`) or re-index zones canonically during serialization.

4. **Internal Connection Hashes (`federated.0a1b2c3d`)**:
   Tableau generates pseudorandom hashes for datasources and calculation IDs (`Calculation_1234567890`).
   *Resolution*: Map calculations by their human caption/name rather than volatile IDs in human-readable YAML specs.

---

## 3. The Unpacking & Packing Specification

To achieve true BI-as-Code, the unpacker deconstructs the monolith into a modular directory:

```
my_workbook/
├── workbook.yaml             # Core properties (version, build, change manifest)
├── datasources/
│   ├── sales_db.yaml         # Connection, relations, tables, column metadata
│   └── parameters.yaml       # All parameter definitions
├── calculations/
│   ├── profit_margin.yaml    # Formula, datatype, role, caption
│   └── customer_rank.yaml    # LOD or window calculation
├── worksheets/
│   ├── sales_by_region.yaml  # Shelves (rows, cols), marks, encodings, filters
│   └── monthly_trends.yaml
└── dashboards/
    └── executive_overview.yaml # Layout tree (containers, widgets, sizing)
```

### Determinism Guarantees
1. **Bi-directional Round-Trip**: `pack(unpack(twb))` results in a valid workbook functionally identical to the source.
2. **Idempotence**: `unpack(pack(unpack(twb))) == unpack(twb)`.
3. **No Loss of Visual Logic**: Shelves, aggregations, filters, marks, and colors are preserved.
4. **Noise Free**: Base64 thumbnails are stripped; volatile window coordinates are normalized.
