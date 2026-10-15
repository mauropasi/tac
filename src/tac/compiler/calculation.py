"""Calculation and Parameter compiler utilities.

Handles formula token rewriting, parameter XML synthesis, and Tableau data type mappings.
"""

import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional

from ..naming import (
    TABLEAU_TYPE_MAP,
    slugify,
    calc_slugify,
    resolve_formula_references,
)


class CalculationCompilerMixin:
    """Mixin providing parameter and formula compilation capabilities."""

    def _build_parameter_column_elem(self, param: Any, parent: ET.Element) -> ET.Element:
        if isinstance(param, str):
            param = {"name": f"[{param}]" if not param.startswith("[") else param, "caption": param.strip("[]"), "datatype": "string", "role": "measure", "type": "nominal"}
        elif isinstance(param, dict):
            param = dict(param)

        if "data_type" in param and "datatype" not in param:
            param["datatype"] = param["data_type"]
        if "name" not in param and "id" in param:
            param["name"] = param["id"]
        if "name" in param and not str(param["name"]).startswith("["):
            param["name"] = f"[{param['name']}]"
        if "caption" not in param and "label" in param:
            param["caption"] = param["label"]
        if "caption" not in param and "name" in param:
            param["caption"] = str(param["name"]).strip("[]")
        if "role" not in param:
            param["role"] = "measure"
        if "type" not in param:
            dt = str(param.get("datatype", "string")).lower()
            param["type"] = "quantitative" if dt in ("real", "integer", "float", "number") else "nominal"

        col = ET.SubElement(parent, "column")
        for attr in ["caption", "datatype", "name", "role", "type"]:
            if attr in param:
                col.set(attr, str(param[attr]))

        domain_type = param.get("domain_type") or param.get("param_domain_type")
        if domain_type:
            col.set("param-domain-type", str(domain_type))

        val = param.get("value") if "value" in param else param.get("default")
        if val is not None:
            val_str = str(val)
            if param.get("datatype") == "string" and not (val_str.startswith('"') and val_str.endswith('"')):
                val_str = f'"{val_str}"'
            col.set("value", val_str)

        # Sequence 1: Calculation (when formula is defined or inferred from default value)
        f_val = param.get("formula")
        if not f_val and val is not None:
            f_val = f'"{val}"' if param.get("datatype") == "string" else str(val)
        if f_val:
            c_elem = ET.SubElement(col, "calculation")
            c_elem.set("class", "tableau")
            c_elem.set("formula", str(f_val))

        # Sequence 2: Aliases
        if "aliases" in param:
            a_parent = ET.SubElement(col, "aliases")
            for k, v in param["aliases"].items():
                a_elem = ET.SubElement(a_parent, "alias")
                k_str = str(k)
                if param.get("datatype") == "string" and not (k_str.startswith('"') and k_str.endswith('"')):
                    k_str = f'"{k_str}"'
                a_elem.set("key", k_str)
                a_elem.set("value", str(v))

        # Sequence 3: Choice (members or range)
        if "allowable_values" in param:
            m_elem = ET.SubElement(col, "members")
            for val_item in param["allowable_values"]:
                mem = ET.SubElement(m_elem, "member")
                val_str = str(val_item)
                if param.get("datatype") == "string" and not (val_str.startswith('"') and val_str.endswith('"')):
                    val_str = f'"{val_str}"'
                mem.set("value", val_str)
        elif "range" in param:
            r_elem = ET.SubElement(col, "range")
            for k, v in param["range"].items():
                attr_name = "granularity" if k == "step" else k
                r_elem.set(attr_name, str(v))
        return col

    def _build_parameters_datasource(self, params_data: Dict[str, Any], parent: ET.Element) -> None:
        p_elem = ET.SubElement(parent, "datasource")
        p_elem.set("hasconnection", "false")
        p_elem.set("inline", "true")
        p_elem.set("name", "Parameters")
        if "version" in params_data:
            p_elem.set("version", str(params_data["version"]))
        aliases_elem = ET.SubElement(p_elem, "aliases")
        aliases_elem.set("enabled", "yes")

        raw_params = params_data.get("parameters", [])
        if isinstance(raw_params, dict):
            params_list = []
            for k, v in raw_params.items():
                if isinstance(v, dict):
                    item = dict(v)
                    if "name" not in item:
                        item["name"] = item.get("id") or f"[{k}]"
                    if "caption" not in item:
                        item["caption"] = item.get("label", k.replace("_", " ").title())
                    params_list.append(item)
                else:
                    params_list.append({"name": f"[{k}]", "caption": k.replace("_", " ").title(), "value": v})
            raw_params = params_list

        for param in raw_params:
            self._build_parameter_column_elem(param, p_elem)
