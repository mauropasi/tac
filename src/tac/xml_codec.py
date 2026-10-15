"""Bidirectional XML ElementTree <-> Dictionary AST Codec."""

import xml.etree.ElementTree as ET
from typing import Any, Dict


def elem_to_dict(elem: ET.Element) -> Dict[str, Any]:
    """Recursively convert generic XML ElementTree into a clean Python dictionary AST."""
    res: Dict[str, Any] = {"tag": elem.tag, "attrib": dict(elem.attrib)}
    children = [elem_to_dict(c) for c in list(elem)]
    if children:
        res["children"] = children
    if not children and elem.text is not None:
        lines = [line.strip() for line in elem.text.splitlines() if line.strip()]
        if len(lines) > 1:
            res["text"] = "\n".join(lines)
        elif len(lines) == 1:
            res["text"] = lines[0]
        else:
            res["text"] = elem.text.strip()
    elif children and elem.text and elem.text.strip():
        res["text"] = elem.text.strip()
    return res


def dict_to_elem(d: Dict[str, Any], parent: ET.Element) -> None:
    """Recursively convert generic dictionary AST back into XML ElementTree."""
    for k, v in d.get("attrib", {}).items():
        parent.set(k, str(v))
    if "text" in d:
        parent.text = d["text"]
    for child in d.get("children", []):
        c_elem = ET.SubElement(parent, child.get("tag", "item"))
        dict_to_elem(child, c_elem)


__all__ = ["elem_to_dict", "dict_to_elem"]
