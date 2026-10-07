# Tableau Public Download Catalog & Capability Mapper

This directory manages authentic **Tableau Public** downloads and maps them into our capability testing matrix.

---

## Directory Structure

```
catalog/tableau_public/
├── README.md                  # Workflow guide (this file)
├── downloads_registry.json    # Deduplication registry (SHA256, URLs, authors)
├── workbooks/                 # Raw downloaded .twbx / .twb files
└── inspected/                 # Automated inspection extraction staging
```

---

## Automated Workflow

### 1. Adding a New Download (with Duplicate Prevention)
Whenever you download a new `.twbx` or `.twb` from Tableau Public:

```bash
python3 scripts/manage_tableau_public.py add ~/Downloads/Superstore_Sales.twbx \
  --url "https://public.tableau.com/app/profile/..." \
  --author "Jane Doe" \
  --notes "Downloaded for LOD cohort testing"
```

**What this does automatically:**
1. Computes the **SHA256 hash** of the file.
2. Checks `downloads_registry.json` — if the file or URL was already downloaded, it **alerts you and prevents duplicates**.
3. Unpacks the `.twbx` into `inspected/` to scan its primary XML.
4. Detects all Tableau features (LODs, Table Calcs, Noodle models, Dual-Axis, DZV, Phone layouts, etc.).
5. Prints an **Inspection Report** recommending which capability folders in `catalog/capabilities/` this workbook fits.

---

### 2. Inspecting an Existing Download
To re-inspect any registered file:

```bash
python3 scripts/manage_tableau_public.py inspect superstore_sales
```

---

### 3. Mapping to a Capability Folder
Once you decide which capability this workbook fulfills (e.g. `CAT-02-01` for LOD expressions):

```bash
python3 scripts/manage_tableau_public.py map superstore_sales CAT-02-01 \
  --notes "Tests FIXED cohort customer order date calculation"
```

**What this does automatically:**
1. Copies the workbook into the matching capability folder (`catalog/capabilities/CAT-02-MODELING-CALCULATIONS/01-lod-expressions/`).
2. Generates the required **`README.md` right next to the file** documenting the original Tableau Public URL, author, SHA256, and rationale.

---

### 4. Listing All Registered Downloads
To view all downloads, file sizes, and where they have been mapped:

```bash
python3 scripts/manage_tableau_public.py list
```

---

### 5. Running the Goal Checker
After mapping files, verify them against the round-trip engine:

```bash
python3 scripts/verify_capabilities.py
```
