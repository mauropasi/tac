"""Dashboard decompiler implementation.

Parses Tableau dashboard XML and recursive layout zones into clean dictionary specifications.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict
from ..xml_normalizer import normalize_uuid


class DashboardDecompilerMixin:
    """Mixin providing dashboard decompiler capabilities."""

    def _parse_dashboard(self, dash: ET.Element) -> Dict[str, Any]:
        data: Dict[str, Any] = {"name": dash.get("name")}

        simple_id = dash.find("simple-id")
        data["simple_id"] = normalize_uuid(simple_id.get("uuid") if simple_id is not None else None, dash.get("name", "Dashboard"))

        dash_style = dash.find("style")
        if dash_style is not None and len(list(dash_style)) > 0:
            data["style"] = self._elem_to_dict(dash_style)

        size = dash.find("size")
        if size is not None:
            data["size"] = {k: v for k, v in size.attrib.items()}

        zones = dash.find("zones")
        if zones is not None:
            root_zone = zones.find("zone")
            if root_zone is not None:
                data["layout"] = self._parse_zone(root_zone)

        devicelayouts_elem = dash.find("devicelayouts")
        if devicelayouts_elem is not None:
            data["devicelayouts"] = self._elem_to_dict(devicelayouts_elem)

        return data

    def _parse_zone(self, zone: ET.Element) -> Dict[str, Any]:
        z_dict: Dict[str, Any] = {
            "type": zone.get("type-v2") or zone.get("type", "container"),
            "h": zone.get("h", "100000"),
            "w": zone.get("w", "100000"),
            "x": zone.get("x", "0"),
            "y": zone.get("y", "0"),
        }
        for k, v in zone.attrib.items():
            if k not in z_dict and k not in ("type", "type-v2"):
                z_dict[k] = v

        child_zones = []
        other_elements = []
        for child in list(zone):
            if child.tag == "zone":
                child_zones.append(self._parse_zone(child))
            elif child.tag == "formatted-text":
                runs = child.findall("run")
                if len(runs) == 1 and not runs[0].attrib and runs[0].text and "\n" not in runs[0].text:
                    z_dict["text"] = runs[0].text.strip()
                else:
                    other_elements.append(self._elem_to_dict(child))
            else:
                other_elements.append(self._elem_to_dict(child))

        if child_zones:
            z_dict["children"] = child_zones
        if other_elements:
            z_dict["zone_elements"] = other_elements

        return z_dict
