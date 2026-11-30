"""XML normalization and noise suppression for Tableau files.

Strips volatile non-functional noise such as:
- Embedded base64 thumbnails (<thumbnails>)
- Screen coordinate jitter and transient window state (<windows>)
- Unstable XML attribute ordering
"""

import uuid
import xml.etree.ElementTree as ET
from typing import Optional


def normalize_uuid(raw_str: Optional[str], fallback_name: str) -> str:
    """Normalize a Tableau simple-id UUID to standard hyphenated uppercase/lowercase pattern."""
    if raw_str:
        cleaned = raw_str.strip("{}")
        if "-" in cleaned and len(cleaned) == 36:
            return f"{{{cleaned}}}"
        if len(cleaned) == 32:
            try:
                return "{" + str(uuid.UUID(cleaned)) + "}"
            except ValueError:
                pass
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_DNS, fallback_name)) + "}"



def strip_thumbnails(root: ET.Element) -> bool:
    """Remove <thumbnails> container element if present."""
    thumbnails = root.find("thumbnails")
    if thumbnails is not None:
        root.remove(thumbnails)
        return True
    return False


def normalize_windows(root: ET.Element) -> None:
    """Normalize <windows> section to retain sheet/dashboard tabs while stripping transient UI coordinates."""
    windows = root.find("windows")
    if windows is None:
        return
    
    # Iterate through child window elements
    for window in list(windows):
        win_class = window.get("class", "worksheet")
        if win_class not in ("worksheet", "dashboard"):
            windows.remove(window)
            continue
        
        # Only retain valid XSD window attributes: class, name, maximized
        allowed_attrs = {"class", "name", "maximized"}
        for k in list(window.attrib.keys()):
            if k not in allowed_attrs:
                del window.attrib[k]
        
        # Retain functional elements (viewpoints, cards, active, device-preview, simple-id)
        # Clear only transient interactive state (selection, coordinates)
        for child in list(window):
            if child.tag not in ("viewpoints", "viewpoint", "active", "device-preview", "cards", "simple-id"):
                window.remove(child)

        # For worksheet windows: ensure cards precedes active according to XSD sequence
        if win_class == "worksheet" and window.find("cards") is None:
            cards = ET.Element("cards")
            window.insert(0, cards)

        # For dashboard windows: ensure viewpoints precedes active according to XSD sequence
        if win_class == "dashboard" and window.find("viewpoints") is None:
            vp = ET.Element("viewpoints")
            window.insert(0, vp)


def canonicalize_element(elem: ET.Element) -> None:
    """Recursively sort attributes and normalize children order for deterministic serialization."""
    # Sort attributes alphabetically
    sorted_attrib = {k: elem.attrib[k] for k in sorted(elem.attrib.keys())}
    elem.attrib.clear()
    elem.attrib.update(sorted_attrib)

    # Clean text whitespace if element only contains whitespace and is not a leaf content element
    if list(elem):
        if elem.text and not elem.text.strip():
            elem.text = None
    elif elem.text and not elem.text.strip() and elem.tag not in ("run", "query", "formula", "comment"):
        elem.text = None
    if elem.tail and not elem.tail.strip():
        elem.tail = None

    for child in elem:
        canonicalize_element(child)


def format_xml(elem: ET.Element, level: int = 0) -> str:
    """Format an XML element tree into clean, deterministic indented text."""
    indent = "  " * level
    tag = elem.tag
    
    # Format sorted attributes
    attrs = []
    for raw_k in sorted(elem.attrib.keys()):
        k = raw_k
        if k.startswith("{http://www.tableausoftware.com/xml/user}"):
            k = "user:" + k.split("}")[1]
        elif k.startswith("{http://www.w3.org/XML/1998/namespace}"):
            k = "xml:" + k.split("}")[1]
        elif k.startswith("{"):
            k = k.split("}")[1]

        v = (
            str(elem.attrib[raw_k])
            .replace("&", "&amp;")
            .replace('"', "&quot;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\r", "&#13;")
            .replace("\n", "&#10;")
        )
        attrs.append(f'{k}="{v}"')
    attr_str = f" {' '.join(attrs)}" if attrs else ""

    children = list(elem)
    text = elem.text

    if not children and not text:
        return f"{indent}<{tag}{attr_str} />\n"
    elif not children and text:
        # Escape text content
        escaped_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return f"{indent}<{tag}{attr_str}>{escaped_text}</{tag}>\n"
    else:
        out = f"{indent}<{tag}{attr_str}>\n"
        if text:
            escaped_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            out += f"{indent}  {escaped_text}\n"
        for child in children:
            out += format_xml(child, level + 1)
        out += f"{indent}</{tag}>\n"
        return out


def to_canonical_xml_string(root: ET.Element) -> str:
    """Return complete XML document string with canonical declaration and indentation."""
    canonicalize_element(root)
    declaration = "<?xml version='1.0' encoding='utf-8' ?>\n"
    return declaration + format_xml(root, 0)


def elem_to_dict(elem: ET.Element) -> dict:
    """Recursively convert generic XML ElementTree into a clean Python dictionary AST."""
    res = {"tag": elem.tag, "attrib": dict(elem.attrib)}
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


def dict_to_elem(d: dict, parent: ET.Element) -> None:
    """Recursively convert generic dictionary AST back into XML ElementTree."""
    for k, v in d.get("attrib", {}).items():
        parent.set(k, str(v))
    if "text" in d:
        parent.text = d["text"]
    for child in d.get("children", []):
        c_elem = ET.SubElement(parent, child.get("tag", "item"))
        dict_to_elem(child, c_elem)

