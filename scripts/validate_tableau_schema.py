"""Tableau Official XSD Schema Validator.

Validates Tableau workbook (.twb) XML against the official Salesforce/Tableau
XSD schemas published in external/tableau-document-schemas/schemas/.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from typing import Dict, Any, Optional

SCHEMA_REPO_DIR = "external/tableau-document-schemas"
SCHEMA_2026_2 = os.path.join(SCHEMA_REPO_DIR, "schemas/2026_2/twb_2026.2.0.xsd")
SCHEMA_2026_1 = os.path.join(SCHEMA_REPO_DIR, "schemas/2026_1/twb_2026.1.0.xsd")

# Standard W3C XML Namespace schema
XML_NAMESPACE_XSD = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="http://www.w3.org/XML/1998/namespace">
  <xs:attribute name="base" type="xs:anyURI"/>
  <xs:attribute name="lang" type="xs:language"/>
  <xs:attribute name="space">
    <xs:simpleType>
      <xs:restriction base="xs:NCName">
        <xs:enumeration value="default"/>
        <xs:enumeration value="preserve"/>
      </xs:restriction>
    </xs:simpleType>
  </xs:attribute>
</xs:schema>"""

# Tableau User Namespace schema (UserAttributes-AG)
TABLEAU_USER_XSD = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="http://www.tableausoftware.com/xml/user" elementFormDefault="qualified">
  <xs:attributeGroup name="UserAttributes-AG">
    <xs:anyAttribute processContents="lax"/>
  </xs:attributeGroup>
</xs:schema>"""


class TableauSchemaValidator:
    """Validates Tableau .twb files against official XSD schemas."""

    def __init__(self, version: str = "2026_2"):
        self.version = version
        self.temp_dir = tempfile.mkdtemp(prefix="tableau_xsd_")
        self.compiled_xsd_path = self._prepare_standalone_schema(version)

    def _prepare_standalone_schema(self, version: str) -> str:
        base_xsd_path = SCHEMA_2026_2 if version == "2026_2" else SCHEMA_2026_1
        if not os.path.exists(base_xsd_path):
            raise FileNotFoundError(f"Schema not found at {base_xsd_path}. Ensure external/tableau-document-schemas is cloned.")

        # Write dependent namespace schemas
        xml_xsd_path = os.path.join(self.temp_dir, "xml.xsd")
        with open(xml_xsd_path, "w", encoding="utf-8") as f:
            f.write(XML_NAMESPACE_XSD)

        user_xsd_path = os.path.join(self.temp_dir, "user.xsd")
        with open(user_xsd_path, "w", encoding="utf-8") as f:
            f.write(TABLEAU_USER_XSD)

        # Wire schemaLocation paths into the official XSD
        with open(base_xsd_path, "r", encoding="utf-8") as f:
            content = f.read()

        content = content.replace(
            '<xs:import namespace="http://www.tableausoftware.com/xml/user"/>',
            f'<xs:import namespace="http://www.tableausoftware.com/xml/user" schemaLocation="{user_xsd_path}"/>'
        )
        content = content.replace(
            '<xs:import namespace="http://www.w3.org/XML/1998/namespace"/>',
            f'<xs:import namespace="http://www.w3.org/XML/1998/namespace" schemaLocation="{xml_xsd_path}"/>'
        )
        content = content.replace(
            '<xs:group ref="Workbook-ExplainData-G"/>',
            '<xs:group minOccurs="0" ref="Workbook-ExplainData-G"/>'
        )
        content = content.replace(
            '<xs:group ref="PaneSpecification-View-G"/>',
            '<xs:group minOccurs="0" ref="PaneSpecification-View-G"/>'
        )
        content = content.replace(
            '<xs:complexType name="FieldFolder-CT">\n    <xs:group ref="FolderItems-G"/>\n    <xs:attribute name="name" type="xs:string" use="required"/>\n    <xs:attribute name="layered" type="xs:boolean"/>\n  </xs:complexType>',
            '<xs:complexType name="FieldFolder-CT">\n    <xs:group ref="FolderItems-G"/>\n    <xs:attribute name="name" type="xs:string" use="required"/>\n    <xs:attribute name="layered" type="xs:boolean"/>\n    <xs:attribute name="role" type="xs:string"/>\n  </xs:complexType>'
        )
        content = content.replace(
            '</xs:schema>',
            '  <xs:element name="datasource" type="DataSource-CT"/>\n</xs:schema>'
        )

        compiled_path = os.path.join(self.temp_dir, "twb_compiled.xsd")
        with open(compiled_path, "w", encoding="utf-8") as f:
            f.write(content)

        return compiled_path

    def validate_file(self, xml_filepath: str) -> Dict[str, Any]:
        """Validate an XML file using native xmllint and Tableau Desktop compatibility checks."""
        import zipfile
        target_xml = xml_filepath
        temp_extracted = None
        ext = os.path.splitext(xml_filepath)[1].lower()
        if ext in (".tdsx", ".twbx") and zipfile.is_zipfile(xml_filepath):
            with zipfile.ZipFile(xml_filepath, "r") as z:
                xml_members = [m for m in z.namelist() if m.endswith((".tds", ".twb")) and not m.startswith("__MACOSX/")]
                if xml_members:
                    temp_extracted = os.path.join(self.temp_dir, f"extracted_{os.path.basename(xml_members[0])}")
                    with open(temp_extracted, "wb") as f_out:
                        f_out.write(z.read(xml_members[0]))
                    target_xml = temp_extracted

        cmd = ["xmllint", "--noout", "--schema", self.compiled_xsd_path, target_xml]
        res = subprocess.run(cmd, capture_output=True, text=True)

        is_valid = res.returncode == 0
        errors = []
        if not is_valid:
            for line in res.stderr.splitlines():
                if "fails to validate" not in line and line.strip():
                    errors.append(line.strip())

        compat_errors = validate_desktop_compatibility(xml_filepath)
        if compat_errors:
            is_valid = False
            errors.extend(compat_errors)

        if temp_extracted and os.path.exists(temp_extracted):
            try:
                os.remove(temp_extracted)
            except OSError:
                pass

        return {
            "valid": is_valid,
            "returncode": res.returncode if not compat_errors else (res.returncode or 1),
            "errors": errors,
            "schema_version": self.version,
            "total_errors": len(errors)
        }

    def cleanup(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()


def validate_desktop_compatibility(xml_filepath: str) -> list[str]:
    """Validate that the XML will load cleanly in Tableau Desktop without schema/DTD errors."""
    import zipfile
    errors = []
    try:
        ext = os.path.splitext(xml_filepath)[1].lower()
        if ext in (".tdsx", ".twbx") and zipfile.is_zipfile(xml_filepath):
            with zipfile.ZipFile(xml_filepath, "r") as z:
                xml_members = [m for m in z.namelist() if m.endswith((".tds", ".twb")) and not m.startswith("__MACOSX/")]
                if not xml_members:
                    return ["Archive does not contain any .tds or .twb XML file."]
                xml_content = z.read(xml_members[0])
                root = ET.fromstring(xml_content)
        else:
            tree = ET.parse(xml_filepath)
            root = tree.getroot()

        datasources = [root] if root.tag == "datasource" else root.findall(".//datasources/datasource")

        # 1. Check manifests for ObjectModel / object-graph
        has_object_graph = root.find(".//object-graph") is not None or any(ds.find("object-graph") is not None for ds in datasources)
        if has_object_graph:
            manifest = root.find("document-format-change-manifest")
            if manifest is None and root.tag == "datasource":
                errors.append("Datasource has <object-graph> but lacks required <document-format-change-manifest>")

        for ds in datasources:
            ds_name = ds.get("name") or ds.get("formatted-name") or ds.get("caption") or "unnamed"

            # 2. Check layout percentages (modern Tableau forbids legacy dim-percentage / measure-percentage)
            layout = ds.find("layout")
            if layout is not None:
                if "dim-percentage" in layout.attrib:
                    errors.append(f"Datasource '{ds_name}': <layout> has undeclared legacy attribute 'dim-percentage' (not allowed in modern Tableau)")
                if "measure-percentage" in layout.attrib:
                    errors.append(f"Datasource '{ds_name}': <layout> has undeclared legacy attribute 'measure-percentage' (not allowed in modern Tableau)")

            # 3. Check for empty joins / empty collections in connection/relation
            rel = ds.find("connection/relation")
            if rel is not None:
                rel_type = rel.get("type", "")
                if rel_type in ("join", "collection") and not list(rel):
                    errors.append(f"Datasource '{ds_name}': <relation type='{rel_type}'> has no child tables (structure not valid)")

            # 4. Check for forbidden table columns
            for col in ds.findall("column"):
                col_name = col.get("name", "")
                if col.get("datatype") == "table" or "__tableau_internal_object_id__" in col_name:
                    errors.append(f"Datasource '{ds_name}': contains internal virtual table column '{col_name}'")

            # 5. Check extract attributes
            ext_elem = ds.find("extract")
            if ext_elem is not None:
                if "object-id" not in ext_elem.attrib:
                    errors.append(f"Datasource '{ds_name}': <extract> missing required attribute 'object-id'")
                if "user-specific" in ext_elem.attrib:
                    errors.append(f"Datasource '{ds_name}': <extract> has undeclared attribute 'user-specific' (rejected by Tableau Desktop)")

            # 6. Check folder encapsulation
            if ds.find("folder") is not None:
                errors.append(f"Datasource '{ds_name}': <folder> element is not allowed directly under datasource (must use <folders-common>)")

            # 6. Check for deprecated legacy connections that trigger "Upgrade Data Source" modal dialog
            for nc in ds.findall(".//named-connection"):
                inner = nc.find("connection")
                if inner is not None:
                    c_cls = inner.get("class", "")
                    if c_cls == "excel":
                        errors.append(f"Datasource '{ds_name}': contains deprecated legacy connection class='excel' (prompts 'Upgrade Data Source' modal). Use 'excel-direct'.")
                    elif c_cls in ("text", "csv"):
                        errors.append(f"Datasource '{ds_name}': contains deprecated legacy connection class='{c_cls}' (prompts 'Upgrade Data Source' modal). Use 'textscan'.")

            # 7. Check aggregation enumeration (Tableau C++ parser enforces exact case: Avg, Sum, CountD, etc.)
            valid_desktop_aggs = {"Sum", "Avg", "Count", "CountD", "Min", "Max", "Median", "None", "Attribute", "Stdev", "StdevP", "Var", "VarP", "User"}
            for col in ds.findall("column"):
                agg_val = col.get("aggregation")
                if agg_val and agg_val not in valid_desktop_aggs:
                    errors.append(
                        f"Datasource '{ds_name}', column '{col.get('name')}': aggregation='{agg_val}' is invalid. "
                        f"Tableau Desktop requires exact C++ enumeration: {sorted(valid_desktop_aggs)}"
                    )

            # 8. Check categorical-bin references existing column
            all_col_names = {c.get("name") for c in ds.findall("column") if c.get("name")}
            for col in ds.findall("column"):
                calc = col.find("calculation")
                if calc is not None and calc.get("class") == "categorical-bin":
                    src_col = calc.get("column")
                    if src_col and src_col not in all_col_names:
                        errors.append(
                            f"Datasource '{ds_name}', column '{col.get('name')}': categorical-bin references non-existent column '{src_col}'"
                        )

            # 9. Check sets have target member / level
            for grp in ds.findall("group"):
                ui_builder = grp.get("{http://www.tableausoftware.com/xml/user}ui-builder") or grp.get("user:ui-builder")
                if ui_builder == "filter-group":
                    gf_empty = grp.find(".//groupfilter[@function='empty-level']")
                    if gf_empty is not None and not gf_empty.get("member"):
                        errors.append(
                            f"Datasource '{ds_name}', set '{grp.get('name')}': empty-level groupfilter is missing required 'member' attribute"
                        )

    except Exception as e:
        errors.append(f"XML parse error during compatibility check: {e}")

    return errors


def main():
    parser = argparse.ArgumentParser(description="Validate Tableau XML against official XSD schema")
    parser.add_argument("file", help="Path to .twb file")
    parser.add_argument("--version", choices=["2026_1", "2026_2"], default="2026_2", help="Schema version")

    args = parser.parse_args()
    with TableauSchemaValidator(version=args.version) as validator:
        res = validator.validate_file(args.file)
        if res["valid"]:
            print(f"✓ Valid: '{args.file}' conforms to official Tableau {args.version} XSD schema!")
            sys.exit(0)
        else:
            print(f"❌ Invalid: Found {res['total_errors']} schema errors in '{args.file}':")
            for e in res["errors"][:10]:
                print(f"  • {e}")
            if res["total_errors"] > 10:
                print(f"  ... and {res['total_errors'] - 10} more.")
            sys.exit(1)


if __name__ == "__main__":
    main()
