# Legacy Tableau Formats & Deprecations Reference

This document parks the architectural research, DTD quirks, and historical differences between pre-2020.2 legacy Tableau and modern Tableau (2020.2 - 2026.2+). 

`tac` explicitly targets **Modern Tableau (Canonical XML)** as its sole target format. The decompiler acts as an ingestion normalizer that upgrades any incoming legacy files to the canonical YAML specification.

---

## 1. The DTD vs XSD Validation Duality

Tableau Desktop uses two different validation engines depending on the file container:

| Engine | Scope | Tag Requirements |
| :--- | :--- | :--- |
| **Official XSD (`twb_2026.2.0.xsd`)** | Modern `.twb` workbooks | `<folders-common><folder>...</folder></folders-common>`<br>`object-id` required on `<extract>` |
| **Native C++ DTD Validator** | Standalone `.tds` / `.tdsx` files | `<folder name="..." role="...">` directly under `<datasource>`<br>Forbids `<folders-common>`<br>Requires `dim-percentage` and `measure-percentage` on `<layout>` |

### Canonical TAC Resolution:
* `tac` emits `<folder name="..." role="...">` directly under `<datasource>`. This is accepted across all Tableau Desktop versions (legacy and modern) and passes patched XSD validation.
* `tac` always provides `dim-percentage="0.5" measure-percentage="0.5"` on `<layout>` to satisfy the native datasource parser.

---

## 2. Pre-2020.2 Flat Physical Extracts vs Modern Object Model

Prior to Tableau 2020.2, Tableau had no logical layer ("noodles"):
* All data sources were flat physical relations (or physical joins).
* The `.hyper` extract file contained a single table named `[Extract].[Extract]`.
* `<extract>` tags did not have an `object-id` attribute.
* `<connection>` had no `<object-graph>`.

In Tableau 2020.2+:
* Every data source uses the Object Model (`<object-graph>`).
* Each logical table has a corresponding object in `<objects>` and maps to physical tables in the `.hyper` database.
* `<extract>` tags require `object-id="..."`.
* Columns in `<metadata-records>` include `<object-id>[table_id]</object-id>`.

---

## 3. Deprecated Connection Drivers

Tableau deprecated its legacy 32-bit Jet/Access-based file connectors:

| Legacy Connection Class | Modern Replacement | Impact if Unconverted |
| :--- | :--- | :--- |
| `class="excel"` | `class="excel-direct"` | Desktop prompts blocking modal: *"Upgrade Data Source to use the new Excel connection"* |
| `class="text"` / `csv` | `class="textscan"` | Desktop prompts blocking modal: *"Upgrade Data Source"* |

### Canonical TAC Normalization:
`tac decompile` automatically upgrades `excel` to `excel-direct` and `text`/`csv` to `textscan`. Recompiled files never prompt the upgrade modal.

---

## 4. Forbidden Attributes in Modern Desktop

Tableau Server/Cloud exports occasionally contain internal attributes that Tableau Desktop rejects upon opening:
* `<extract user-specific="false">` $\rightarrow$ Throws `attribute 'user-specific' is not declared for element 'extract'`.
* `tac` strips `user-specific` upon decompilation and compilation.
