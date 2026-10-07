"""Tableau Public Ingestion, Registry, Inspection & Capability Mapping Tool.

Manages catalog/tableau_public downloads:
- Prevents duplicate downloads via SHA256 checksums and URL registry.
- Inspects workbooks to detect datasources, calculations, marks, and layout features.
- Maps discovered features to target folders in catalog/capabilities/ with automated README.md provenance.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional


REGISTRY_PATH = "catalog/tableau_public/downloads_registry.json"
WORKBOOKS_DIR = "catalog/tableau_public/workbooks"
INSPECTED_DIR = "catalog/tableau_public/inspected"
CAPABILITIES_BASE = "catalog/capabilities"


def compute_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def load_registry() -> Dict[str, Any]:
    if os.path.exists(REGISTRY_PATH):
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"downloads": []}


def save_registry(registry: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(REGISTRY_PATH), exist_ok=True)
    with open(REGISTRY_PATH, "w", encoding="utf-8") as f:
        json.dump(registry, f, indent=2)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "_", cleaned) or "unnamed"


def find_capability_folder(cap_id: str) -> Optional[tuple[str, str]]:
    """Find category and folder for capability ID e.g. CAT-02-01."""
    if not os.path.exists(CAPABILITIES_BASE):
        return None
    parts = cap_id.split("-")
    target_cat_prefix = f"{parts[0]}-{parts[1]}" if len(parts) >= 2 else ""
    sub_id = parts[-1] if len(parts) >= 3 else cap_id

    for cat in sorted(os.listdir(CAPABILITIES_BASE)):
        if target_cat_prefix and not cat.startswith(target_cat_prefix):
            continue
        cat_path = os.path.join(CAPABILITIES_BASE, cat)
        if not os.path.isdir(cat_path):
            continue
        for sf in sorted(os.listdir(cat_path)):
            if sf.startswith(sub_id) or cap_id in sf:
                return cat, os.path.join(cat_path, sf)
    return None


def register_download(filepath: str, url: str = "", author: str = "", notes: str = "") -> Dict[str, Any]:
    if not os.path.exists(filepath):
        print(f"Error: File '{filepath}' does not exist.", file=sys.stderr)
        sys.exit(1)

    os.makedirs(WORKBOOKS_DIR, exist_ok=True)
    file_sha = compute_sha256(filepath)
    registry = load_registry()

    # Check for duplicates
    for entry in registry["downloads"]:
        if entry["sha256"] == file_sha:
            print(f"⚠️  DUPLICATE DETECTED: File matches existing entry '{entry['id']}' ({entry['filename']}) by SHA256.")
            print(f"   Stored at: {entry.get('stored_path')}")
            return entry
        if url and entry.get("url") == url:
            print(f"⚠️  DUPLICATE DETECTED: URL '{url}' is already registered as '{entry['id']}'.")
            return entry

    fname = os.path.basename(filepath)
    entry_id = slugify(fname.rsplit(".", 1)[0])

    # Ensure unique ID
    existing_ids = {e["id"] for e in registry["downloads"]}
    base_id = entry_id
    counter = 1
    while entry_id in existing_ids:
        entry_id = f"{base_id}_{counter}"
        counter += 1

    dest_path = os.path.join(WORKBOOKS_DIR, fname)
    if os.path.abspath(filepath) != os.path.abspath(dest_path):
        shutil.copy2(filepath, dest_path)

    new_entry = {
        "id": entry_id,
        "filename": fname,
        "stored_path": dest_path,
        "url": url or "Tableau Public Download",
        "author": author or "Unknown Author",
        "notes": notes,
        "sha256": file_sha,
        "size_bytes": os.path.getsize(dest_path),
        "registered_at": datetime.datetime.now().isoformat(),
        "features_detected": [],
        "mapped_capabilities": [],
    }

    registry["downloads"].append(new_entry)
    save_registry(registry)
    print(f"✓ Registered new download: [{entry_id}] ({fname}) - {new_entry['size_bytes']} bytes")
    print(f"  SHA256: {file_sha[:16]}...")
    return new_entry


def inspect_download(target_identifier: str) -> Dict[str, Any]:
    registry = load_registry()
    entry = None
    for e in registry["downloads"]:
        if e["id"] == target_identifier or e["filename"] == target_identifier:
            entry = e
            break

    if not entry:
        # Check if direct file path
        if os.path.exists(target_identifier):
            entry = register_download(target_identifier)
        else:
            print(f"Error: Identifier or file '{target_identifier}' not found in registry.", file=sys.stderr)
            sys.exit(1)

    file_path = entry["stored_path"]
    inspect_target_dir = os.path.join(INSPECTED_DIR, entry["id"])
    os.makedirs(inspect_target_dir, exist_ok=True)

    primary_xml_path = None
    packaged_assets = []

    if zipfile.is_zipfile(file_path):
        print(f"Unpacking archive for inspection: {entry['filename']}...")
        with zipfile.ZipFile(file_path, "r") as zf:
            zf.extractall(inspect_target_dir)
            for name in zf.namelist():
                if name.endswith((".twb", ".tds")):
                    primary_xml_path = os.path.join(inspect_target_dir, name)
                else:
                    packaged_assets.append(name)
    else:
        primary_xml_path = file_path

    if not primary_xml_path or not os.path.exists(primary_xml_path):
        print(f"Error: Could not find XML document inside '{file_path}'.", file=sys.stderr)
        return {}

    # Parse and scan XML
    tree = ET.parse(primary_xml_path)
    root = tree.getroot()

    detected_features = []
    recommended_caps = []

    # 1. Datasource scanning
    for ds in root.iter("datasource"):
        ds_name = ds.get("name", "")
        if ds_name == "Parameters":
            detected_features.append("Parameters Datasource")
            recommended_caps.append("CAT-02-03")
            continue

        conn = ds.find("connection")
        if conn is not None:
            c_class = conn.get("class", "")
            if c_class == "sqlproxy":
                detected_features.append("Published Datasource (sqlproxy)")
                recommended_caps.append("CAT-01-06")
            elif c_class in ("excel-direct", "textscan"):
                detected_features.append(f"Flatfile ({c_class})")
                recommended_caps.append("CAT-01-01")
            elif c_class in ("snowflake", "postgres", "bigquery"):
                detected_features.append(f"Cloud Warehouse ({c_class})")
                recommended_caps.append("CAT-01-07")

            for rel in conn.iter("relation"):
                r_type = rel.get("type", "")
                if r_type == "project":
                    detected_features.append("Logical Model (Noodle Relationships)")
                    recommended_caps.append("CAT-01-04")
                elif r_type == "join":
                    detected_features.append("Physical Join Tree")
                    recommended_caps.append("CAT-01-03")
                elif r_type == "union":
                    detected_features.append("Table Union")
                    recommended_caps.append("CAT-01-05")
                elif r_type == "text":
                    detected_features.append("Custom SQL Query")
                    recommended_caps.append("CAT-01-02")

        if ds.find("extract") is not None:
            detected_features.append("Extract Definition (<extract>)")
            recommended_caps.append("CAT-01-08")

        for col in ds.findall("column"):
            calc = col.find("calculation")
            if calc is not None:
                formula = calc.get("formula", "")
                if "{" in formula and "}" in formula and any(kw in formula for kw in ["FIXED", "INCLUDE", "EXCLUDE"]):
                    detected_features.append("LOD Expressions")
                    recommended_caps.append("CAT-02-01")
                if any(kw in formula for kw in ["RUNNING_", "WINDOW_", "RANK", "LOOKUP"]):
                    detected_features.append("Table Calculations")
                    recommended_caps.append("CAT-02-02")
                if calc.get("class") == "bin":
                    detected_features.append("Numeric Bins")
                    recommended_caps.append("CAT-02-05")

            if col.find("aliases") is not None:
                detected_features.append("Field Aliases")
                recommended_caps.append("CAT-02-06")

    # 2. Worksheets & Visuals
    for ws in root.iter("worksheet"):
        panes = ws.find(".//panes")
        if panes is not None and len(panes.findall("pane")) > 1:
            detected_features.append("Dual-Axis / Multi-Pane")
            recommended_caps.append("CAT-03-01")
            recommended_caps.append("CAT-03-02")

        for mark in ws.iter("mark"):
            m_class = mark.get("class")
            if m_class in ("shape", "pie", "area", "density"):
                detected_features.append(f"Specialty Mark ({m_class})")
                recommended_caps.append("CAT-03-04")

        for col in ws.iter("column"):
            sem_role = col.get("semantic-role", "")
            if "Geographical" in sem_role:
                detected_features.append("Geospatial Geographic Role")
                recommended_caps.append("CAT-03-03")

        if ws.find(".//reference-line") is not None:
            detected_features.append("Reference Lines / Bands")
            recommended_caps.append("CAT-03-05")

        for run in ws.iter("run"):
            if run.text and "<Sheet name=" in run.text:
                detected_features.append("Viz-in-Tooltip")
                recommended_caps.append("CAT-03-06")

    # 3. Dashboards
    for dash in root.iter("dashboard"):
        if dash.find("devicelayouts") is not None:
            detected_features.append("Device Designer (Phone/Tablet)")
            recommended_caps.append("CAT-04-04")

        for z in dash.iter("zone"):
            if any("DynamicZoneVisibility" in k for k in z.attrib.keys()):
                detected_features.append("Dynamic Zone Visibility (DZV)")
                recommended_caps.append("CAT-04-03")

    if root.find(".//actions") is not None and len(root.find(".//actions").findall("action")) > 0:
        detected_features.append("Dashboard Actions")
        recommended_caps.append("CAT-04-05")

    # 4. Packaging
    if any(a.endswith(".hyper") for a in packaged_assets):
        detected_features.append("Packaged Hyper Extract")
        recommended_caps.append("CAT-05-01")
    if any("Shapes" in a or "Image" in a for a in packaged_assets):
        detected_features.append("Custom Shapes / Images")
        recommended_caps.append("CAT-05-02")
    if root.find("preferences") is not None and root.find("preferences").find("color-palette") is not None:
        detected_features.append("Preferences Color Palettes")
        recommended_caps.append("CAT-05-03")

    unique_features = sorted(list(set(detected_features)))
    unique_caps = sorted(list(set(recommended_caps)))

    # Update registry entry
    entry["features_detected"] = unique_features
    save_registry(registry)

    print("\n" + "=" * 70)
    print(f"Inspection Report for: {entry['filename']} [{entry['id']}]")
    print(f"Author: {entry['author']} | URL: {entry['url']}")
    print("=" * 70)
    print(f"Detected Features ({len(unique_features)}):")
    for f in unique_features:
        print(f"  • {f}")

    print(f"\nRecommended Capability Targets ({len(unique_caps)}):")
    for c in unique_caps:
        folder_match = find_capability_folder(c)
        f_name = folder_match[1] if folder_match else "Unknown"
        print(f"  ➜ {c}: {f_name}")
    print("=" * 70)

    return {
        "id": entry["id"],
        "features": unique_features,
        "recommended_capabilities": unique_caps,
    }


def map_download_to_capability(entry_id: str, cap_id: str, notes: str = "") -> None:
    registry = load_registry()
    entry = None
    for e in registry["downloads"]:
        if e["id"] == entry_id or e["filename"] == entry_id:
            entry = e
            break

    if not entry:
        print(f"Error: Entry '{entry_id}' not found in registry.", file=sys.stderr)
        sys.exit(1)

    folder_match = find_capability_folder(cap_id)
    if not folder_match:
        print(f"Error: Capability '{cap_id}' not found in catalog/capabilities/.", file=sys.stderr)
        sys.exit(1)

    cat, target_folder = folder_match
    os.makedirs(target_folder, exist_ok=True)

    dest_file = os.path.join(target_folder, entry["filename"])
    shutil.copy2(entry["stored_path"], dest_file)

    # Create README.md right next to the file
    readme_path = os.path.join(target_folder, "README.md")
    readme_content = f"""# Capability Test: {cap_id} ({os.path.basename(target_folder)})

## Provenance
- **Source**: Tableau Public Download
- **Original URL**: [{entry.get('url')}]({entry.get('url')})
- **Author**: {entry.get('author')}
- **File**: `{entry['filename']}`
- **SHA256**: `{entry['sha256']}`
- **Mapped Date**: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## Rationale & Focus
{notes or f"Imported to test capability {cap_id} based on detected features: {', '.join(entry.get('features_detected', []))}."}

## Adjustments / Transformations
- *None (Direct authentic download without manual XML modification).*
"""
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)

    if cap_id not in entry["mapped_capabilities"]:
        entry["mapped_capabilities"].append(cap_id)
        save_registry(registry)

    print(f"\n✓ Mapped '{entry['filename']}' -> {target_folder}/")
    print(f"  Created provenance documentation: {readme_path}")


def list_downloads() -> None:
    registry = load_registry()
    downloads = registry.get("downloads", [])
    print("\n" + "=" * 90)
    print(f"Tableau Public Downloads Registry ({len(downloads)} registered)")
    print("=" * 90)
    if not downloads:
        print("  (No files registered yet. Use 'add' command to register downloads).")
    for d in downloads:
        mapped = ", ".join(d.get("mapped_capabilities", [])) or "None"
        features_cnt = len(d.get("features_detected", []))
        print(f"• ID: {d['id']:<25} | File: {d['filename']:<30} | {d['size_bytes']/1024:.1f} KB")
        print(f"  Author: {d.get('author', 'Unknown'):<20} | URL: {d.get('url', 'N/A')}")
        print(f"  Detected Features: {features_cnt} | Mapped: [{mapped}]")
        print("-" * 90)


def main():
    parser = argparse.ArgumentParser(description="Manage Tableau Public downloads, inspections, and capability mappings.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. Add
    add_p = subparsers.add_parser("add", help="Register a downloaded .twbx or .twb file")
    add_p.add_argument("file", help="Path to downloaded file")
    add_p.add_argument("--url", default="", help="Tableau Public URL")
    add_p.add_argument("--author", default="", help="Author name")
    add_p.add_argument("--notes", default="", help="Optional notes")

    # 2. Inspect
    inspect_p = subparsers.add_parser("inspect", help="Inspect a workbook XML and discover matching capabilities")
    inspect_p.add_argument("identifier", help="ID or file path to inspect")

    # 3. Map
    map_p = subparsers.add_parser("map", help="Map a workbook to a capability folder with README.md provenance")
    map_p.add_argument("id", help="Workbook entry ID")
    map_p.add_argument("capability", help="Capability ID (e.g. CAT-02-01)")
    map_p.add_argument("--notes", default="", help="Rationale/transformation notes")

    # 4. List
    subparsers.add_parser("list", help="List all registered downloads")

    args = parser.parse_args()

    if args.command == "add":
        entry = register_download(args.file, args.url, args.author, args.notes)
        inspect_download(entry["id"])
    elif args.command == "inspect":
        inspect_download(args.identifier)
    elif args.command == "map":
        map_download_to_capability(args.id, args.capability, args.notes)
    elif args.command == "list":
        list_downloads()


if __name__ == "__main__":
    main()
