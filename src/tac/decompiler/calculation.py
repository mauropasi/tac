import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional, Tuple
from ..naming import (
    slugify,
    calc_slugify,
    resolve_formula_references,
)


class CalculationDecompilerMixin:
    """Mixin for decompiling parameters and calculation columns."""

    def _parse_single_parameter_column(self, col: ET.Element) -> Tuple[str, Dict[str, Any]]:
        raw_name = col.get("name", "")
        caption = col.get("caption")
        slug = slugify(caption) if caption else slugify(raw_name.strip("[]"))

        datatype = col.get("datatype", "string")
        val: Any = col.get("value")
        if val and isinstance(val, str) and val.startswith('"') and val.endswith('"') and len(val) >= 2:
            val = val[1:-1]
        elif val:
            if datatype == "integer" and str(val).isdigit():
                val = int(val)
            elif datatype == "real":
                try:
                    val = float(val)
                except ValueError:
                    pass
            elif datatype == "boolean":
                val = (str(val).lower() == "true")

        p_data: Dict[str, Any] = {
            "data_type": datatype,
        }
        if caption:
            p_data["label"] = caption
        if getattr(self, "preserve_ids", False) or raw_name != f"[{slug}]":
            p_data["id"] = raw_name

        if val is not None:
            p_data["value"] = val

        domain_type = col.get("param-domain-type")
        if domain_type and domain_type != "all":
            p_data["domain_type"] = domain_type

        range_elem = col.find("range")
        if range_elem is not None:
            r_dict = {}
            for k, v in range_elem.attrib.items():
                attr = "granularity" if k == "step" else k
                r_dict[attr] = v
            p_data["range"] = r_dict

        members_elem = col.find("members")
        if members_elem is not None:
            members = []
            for m in members_elem.findall("member"):
                m_val = m.get("value")
                if m_val is not None:
                    if m_val.startswith('"') and m_val.endswith('"') and len(m_val) >= 2:
                        m_val = m_val[1:-1]
                    members.append(m_val)
            if members:
                p_data["allowable_values"] = members

        alias_parent = col.find("aliases")
        if alias_parent is not None:
            aliases = {}
            for a in alias_parent.findall("alias"):
                k = a.get("key", "").strip('"')
                aliases[k] = a.get("value")
            if aliases:
                p_data["aliases"] = aliases

        calc_elem = col.find("calculation")
        if calc_elem is not None:
            f = calc_elem.get("formula", "").strip()
            if f.startswith('"') and f.endswith('"') and len(f) >= 2:
                f_inner = f[1:-1]
            else:
                f_inner = f
            if f_inner != str(val) and f != str(val):
                p_data["formula"] = f

        return slug, {k: v for k, v in p_data.items() if v is not None}

    def _parse_parameters_datasource(self, ds: ET.Element) -> Dict[str, Any]:
        params_dict = {}
        for col in ds.findall("column"):
            slug, p_data = self._parse_single_parameter_column(col)
            if slug and p_data:
                base_slug = slug
                cnt = 2
                while slug in params_dict:
                    slug = f"{base_slug}_{cnt}"
                    cnt += 1
                params_dict[slug] = p_data
        res = {"parameters": params_dict}
        if ds.get("version"):
            res["version"] = ds.get("version")
        return res


__all__ = [
    "slugify",
    "calc_slugify",
    "resolve_formula_references",
    "CalculationDecompilerMixin",
]

