"""Catalog Profiler & Schema Scanner.

Scans all ingested Tableau XML documents, extracts all unique XML features,
and reports a feature matrix across all catalog workbooks and datasources.
"""

import os
import json
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Set


def profile_file(xml_path: str) -> Dict[str, Any]:
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception as e:
        return {"error": str(e), "file": xml_path}

    profile: Dict[str, Any] = {
        "file": os.path.basename(xml_path),
        "root_tag": root.tag,
        "version": root.get("version"),
        "original_version": root.get("original-version"),
        "source_build": root.get("source-build"),
        "datasources": [],
        "worksheets": [],
        "dashboards": [],
        "unique_xml_tags": set(),
        "has_thumbnails": root.find("thumbnails") is not None,
    }

    # Collect all unique XML tags in document
    for elem in root.iter():
        profile["unique_xml_tags"].add(elem.tag)

    # 1. Datasources profile
    ds_parent = root.find("datasources") if root.tag == "workbook" else [root]
    if ds_parent is not None:
        datasources = ds_parent.findall("datasource") if root.tag == "workbook" else [root]
        for ds in datasources:
            ds_info = {
                "name": ds.get("name"),
                "caption": ds.get("caption") or ds.get("formatted-name"),
                "role": ds.get("role"),
                "connections": [],
                "relation_types": [],
                "columns_count": len(ds.findall("column")),
                "calculations_count": 0,
                "has_lods": False,
            }
            conn = ds.find("connection")
            if conn is not None:
                ds_info["connections"].append(conn.get("class"))
                for nc in conn.iter("named-connection"):
                    inner = nc.find("connection")
                    if inner is not None:
                        ds_info["connections"].append(inner.get("class"))
                for rel in conn.iter("relation"):
                    ds_info["relation_types"].append(rel.get("type"))

            for col in ds.findall("column"):
                calc = col.find("calculation")
                if calc is not None:
                    ds_info["calculations_count"] += 1
                    formula = calc.get("formula", "")
                    if "{" in formula and "}" in formula and ("FIXED" in formula or "INCLUDE" in formula or "EXCLUDE" in formula):
                        ds_info["has_lods"] = True

            profile["datasources"].append(ds_info)

    # 2. Worksheets profile
    ws_parent = root.find("worksheets")
    if ws_parent is not None:
        for ws in ws_parent.findall("worksheet"):
            ws_info = {
                "name": ws.get("name"),
                "mark_types": [],
                "has_filters": False,
                "has_encodings": False,
            }
            table = ws.find("table")
            if table is not None:
                for mark in table.iter("mark"):
                    ws_info["mark_types"].append(mark.get("class"))
                if table.find("view") is not None and table.find("view").find("filter") is not None:
                    ws_info["has_filters"] = True
                if table.find("panes") is not None and table.find("panes").find(".//encodings") is not None:
                    ws_info["has_encodings"] = True
            profile["worksheets"].append(ws_info)

    # 3. Dashboards profile
    dash_parent = root.find("dashboards")
    if dash_parent is not None:
        for dash in dash_parent.findall("dashboard"):
            dash_info = {
                "name": dash.get("name"),
                "has_device_layouts": dash.find("devicelayouts") is not None,
                "zone_count": len(dash.findall(".//zone")),
                "zone_types": list({z.get("type-v2") or z.get("type") for z in dash.findall(".//zone") if (z.get("type-v2") or z.get("type"))}),
            }
            profile["dashboards"].append(dash_info)

    profile["unique_xml_tags"] = sorted(list(profile["unique_xml_tags"]))
    return profile


def profile_catalog(base_dir: str = "catalog") -> None:
    manifest_path = os.path.join(base_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        print(f"No manifest found at {manifest_path}. Run catalog_ingest.py first.")
        return

    with open(manifest_path, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    profiles = []
    print(f"\nProfiling {len(catalog)} catalog entries...")
    for item in catalog:
        xml_path = item.get("primary_xml")
        if xml_path and os.path.exists(xml_path):
            p = profile_file(xml_path)
            profiles.append(p)
            print(f"  ✓ Profiled {item['name']} ({p.get('version')}) - {len(p.get('worksheets', []))} sheets, {len(p.get('dashboards', []))} dashboards")

    out_path = os.path.join(base_dir, "catalog_profile.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(profiles, f, indent=2)

    print(f"\nProfiling complete! Summary saved to {out_path}")


if __name__ == "__main__":
    profile_catalog()
