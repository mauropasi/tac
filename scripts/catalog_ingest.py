"""Catalog Ingest & Archive Handler.

Scans catalog/workbooks and catalog/datasources for .twbx, .twb, .tdsx, and .tds files.
Automatically unzips packaged files (.twbx/.tdsx) to extract the primary XML and assets.
"""

import os
import shutil
import zipfile
import json
from typing import Dict, Any, List


def ingest_catalog(base_dir: str = "catalog") -> Dict[str, Any]:
    workbooks_dir = os.path.join(base_dir, "workbooks")
    datasources_dir = os.path.join(base_dir, "datasources")
    unpacked_staging = os.path.join(base_dir, "unpacked")

    os.makedirs(workbooks_dir, exist_ok=True)
    os.makedirs(datasources_dir, exist_ok=True)
    os.makedirs(unpacked_staging, exist_ok=True)

    catalog_entries: List[Dict[str, Any]] = []

    # 1. Process Workbooks (.twbx and .twb)
    for fname in sorted(os.listdir(workbooks_dir)):
        fpath = os.path.join(workbooks_dir, fname)
        if os.path.isdir(fpath):
            continue

        if fname.endswith(".twbx"):
            stem = fname[:-5]
            target_dir = os.path.join(unpacked_staging, stem)
            os.makedirs(target_dir, exist_ok=True)
            print(f"Extracting .twbx: {fname} -> {target_dir}")
            
            with zipfile.ZipFile(fpath, "r") as zf:
                zf.extractall(target_dir)

            # Find the primary .twb inside
            twb_files = [f for f in os.listdir(target_dir) if f.endswith(".twb")]
            if twb_files:
                catalog_entries.append({
                    "name": stem,
                    "type": "twbx",
                    "original_file": fpath,
                    "extracted_dir": target_dir,
                    "primary_xml": os.path.join(target_dir, twb_files[0]),
                })
        elif fname.endswith(".twb"):
            stem = fname[:-4]
            catalog_entries.append({
                "name": stem,
                "type": "twb",
                "original_file": fpath,
                "extracted_dir": None,
                "primary_xml": fpath,
            })

    # 2. Process Datasources (.tdsx and .tds)
    for fname in sorted(os.listdir(datasources_dir)):
        fpath = os.path.join(datasources_dir, fname)
        if os.path.isdir(fpath):
            continue

        if fname.endswith(".tdsx"):
            stem = fname[:-5]
            target_dir = os.path.join(unpacked_staging, stem)
            os.makedirs(target_dir, exist_ok=True)
            print(f"Extracting .tdsx: {fname} -> {target_dir}")
            
            with zipfile.ZipFile(fpath, "r") as zf:
                zf.extractall(target_dir)

            tds_files = [f for f in os.listdir(target_dir) if f.endswith(".tds")]
            if tds_files:
                catalog_entries.append({
                    "name": stem,
                    "type": "tdsx",
                    "original_file": fpath,
                    "extracted_dir": target_dir,
                    "primary_xml": os.path.join(target_dir, tds_files[0]),
                })
        elif fname.endswith(".tds"):
            stem = fname[:-4]
            catalog_entries.append({
                "name": stem,
                "type": "tds",
                "original_file": fpath,
                "extracted_dir": None,
                "primary_xml": fpath,
            })

    manifest_path = os.path.join(base_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(catalog_entries, f, indent=2)

    print(f"\nCatalog Ingest complete. Indexed {len(catalog_entries)} items -> {manifest_path}")
    return {"count": len(catalog_entries), "items": catalog_entries}


if __name__ == "__main__":
    ingest_catalog()
