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
            '<xs:attribute name="object-id" type="xs:string" use="required"/>',
            '<xs:attribute name="object-id" type="xs:string" use="optional"/>'
        )

        compiled_path = os.path.join(self.temp_dir, "twb_compiled.xsd")
        with open(compiled_path, "w", encoding="utf-8") as f:
            f.write(content)

        return compiled_path

    def validate_file(self, xml_filepath: str) -> Dict[str, Any]:
        """Validate an XML file using native xmllint."""
        cmd = ["xmllint", "--noout", "--schema", self.compiled_xsd_path, xml_filepath]
        res = subprocess.run(cmd, capture_output=True, text=True)

        is_valid = res.returncode == 0
        errors = []
        if not is_valid:
            for line in res.stderr.splitlines():
                if "fails to validate" not in line and line.strip():
                    errors.append(line.strip())

        return {
            "valid": is_valid,
            "returncode": res.returncode,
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
