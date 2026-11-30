"""Dashboard compiler implementation.

Handles Tableau dashboard XML generation, layout tree zones, and sheet embedding.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple
from ...utils.xml_utils import normalize_uuid, dict_to_elem


def extract_sheets_from_layout(layout: Dict[str, Any], valid_sheets: List[str]) -> List[str]:
    res = []
    s_name = layout.get("name")
    if s_name and s_name in valid_sheets and s_name not in res:
        res.append(s_name)
    for child in layout.get("children", []):
        for s in extract_sheets_from_layout(child, valid_sheets):
            if s not in res:
                res.append(s)
    return res


def build_zone_elem(
    zone_data: Dict[str, Any], parent: ET.Element, zone_id_counter: int = 1
) -> Tuple[ET.Element, int]:
    zone = ET.SubElement(parent, "zone")

    # First copy any attributes from attrib dict if present
    for k, v in zone_data.get("attrib", {}).items():
        zone.set(k, str(v))

    # Copy top-level keys as attributes if not reserved
    for k, v in zone_data.items():
        if k not in ("children", "zone_elements", "attrib", "tag", "text", "type", "name", "param"):
            if k not in zone.attrib:
                zone.set(k, str(v))

    if "name" in zone_data:
        zone.set("name", str(zone_data["name"]))
    if "param" in zone_data:
        zone.set("param", str(zone_data["param"]))

    if "type" in zone_data:
        z_type = str(zone_data["type"])
        if "type-v2" not in zone.attrib and "type" not in zone.attrib:
            zone.set("type-v2", z_type)

    if "id" not in zone.attrib:
        zone.set("id", str(zone_id_counter))
        zone_id_counter += 1

    # 1. Child zones
    for child in zone_data.get("children", []):
        _, zone_id_counter = build_zone_elem(child, zone, zone_id_counter)

    # 2. Formatted text
    if "text" in zone_data and not any(e.get("tag") == "formatted-text" for e in zone_data.get("zone_elements", [])):
        f_text = ET.SubElement(zone, "formatted-text")
        run = ET.SubElement(f_text, "run")
        run.text = zone_data["text"]

    # 3. Trailing elements (zone-style, layout-cache)
    for elem_dict in zone_data.get("zone_elements", []):
        el = ET.SubElement(zone, elem_dict.get("tag", "item"))
        dict_to_elem(elem_dict, el)

    return zone, zone_id_counter


def build_dashboard_elem(
    dash_data: Dict[str, Any], parent: ET.Element, zone_id_counter: int = 1
) -> Tuple[ET.Element, int]:
    dash = ET.SubElement(parent, "dashboard")
    dash.set("name", dash_data.get("name", "Dashboard"))

    if "style" in dash_data and isinstance(dash_data["style"], dict):
        s_elem = ET.SubElement(dash, "style")
        dict_to_elem(dash_data["style"], s_elem)

    if "size" in dash_data:
        size_elem = ET.SubElement(dash, "size")
        for k, v in dash_data["size"].items():
            size_elem.set(k, str(v))

    if "layout" in dash_data:
        zones_elem = ET.SubElement(dash, "zones")
        _, zone_id_counter = build_zone_elem(dash_data["layout"], zones_elem, 1)

    if "devicelayouts" in dash_data and isinstance(dash_data["devicelayouts"], dict):
        dl_elem = ET.SubElement(dash, "devicelayouts")
        dict_to_elem(dash_data["devicelayouts"], dl_elem)

    # Simple-id for modern Tableau 2026 XSD compliance (must follow size and zones)
    norm_uuid = normalize_uuid(dash_data.get("simple_id"), dash_data.get("name", "Dashboard"))
    simple_id = ET.SubElement(dash, "simple-id")
    simple_id.set("uuid", norm_uuid)

    return dash, zone_id_counter


__all__ = [
    "build_dashboard_elem",
    "build_zone_elem",
    "extract_sheets_from_layout",
]
