"""Capabilities Goal Checker & Round-Trip Verification Harness.

Scans catalog/capabilities/ for test files, runs full two-way round-trip
unpacker and packer cycles, verifies idempotence, and outputs progress.
"""

import os
import shutil
import tempfile
import json
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Optional

import sys
sys.path.insert(0, os.path.abspath("src"))
sys.path.insert(0, os.path.abspath("."))

from tac import TableauDecompiler, TableauCompiler
from tac.yaml_codec import load_yaml
from scripts.validate_tableau_schema import TableauSchemaValidator


def verify_file(filepath: str, validator: Optional[TableauSchemaValidator] = None) -> Dict[str, Any]:
    """Test a single .twb or .tds file for full round-trip idempotence and XSD schema compliance."""
    temp_dir = tempfile.mkdtemp()
    try:
        dir_1 = os.path.join(temp_dir, "cycle_1")
        packed_file = os.path.join(temp_dir, "recompiled.twb" if filepath.endswith(".twb") else "recompiled.tds")
        dir_2 = os.path.join(temp_dir, "cycle_2")

        # 1. Decompile source (using lossless AST for byte-level idempotence verification)
        u1 = TableauDecompiler.from_file(filepath)
        res1 = u1.decompile(dir_1, format="ast")

        # 2. Compile to XML
        compiler = TableauCompiler(dir_1)
        packed_xml = compiler.compile()
        with open(packed_file, "w", encoding="utf-8") as f:
            f.write(packed_xml)

        # 3. Decompile recompiled
        u2 = TableauDecompiler.from_file(packed_file)
        res2 = u2.decompile(dir_2, format="ast")

        # 4. Compare all YAML files between dir_1 and dir_2
        discrepancies = []
        files_checked = 0
        for root_dir, dirs, files in os.walk(dir_1):
            rel_dir = os.path.relpath(root_dir, dir_1)
            target_dir = os.path.join(dir_2, rel_dir)
            for fname in files:
                if not fname.endswith(".yaml"):
                    continue
                files_checked += 1
                f1_path = os.path.join(root_dir, fname)
                f2_path = os.path.join(target_dir, fname)
                if not os.path.exists(f2_path):
                    discrepancies.append(f"Missing file in cycle 2: {fname}")
                    continue
                with open(f1_path, "r", encoding="utf-8") as f1, open(f2_path, "r", encoding="utf-8") as f2:
                    c1 = f1.read()
                    c2 = f2.read()
                    if c1 != c2:
                        discrepancies.append(f"Content diff in {rel_dir}/{fname}")

        # 5. Check thumbnails stripped
        root_elem = ET.fromstring(packed_xml)
        has_thumbnails = root_elem.find("thumbnails") is not None

        # 6. Validate recompiled XML against official Tableau 2026 XSD schema and Desktop compatibility rules
        schema_valid = True
        schema_errors = []
        if validator:
            schema_res = validator.validate_file(packed_file)
            if not schema_res["valid"]:
                schema_valid = False
                schema_errors.extend(schema_res.get("errors", []))

            # Also compile and validate all modular datasources as standalone .tds files
            ds_dir = os.path.join(dir_1, "datasources")
            if os.path.isdir(ds_dir):
                for ds_yaml in sorted(os.listdir(ds_dir)):
                    if ds_yaml.endswith(".yaml") and ds_yaml != "parameters.yaml":
                        ds_full = os.path.join(ds_dir, ds_yaml)
                        ds_compiler = TableauCompiler(ds_full)
                        ds_xml = ds_compiler.compile()
                        tmp_ds_tds = os.path.join(temp_dir, f"{os.path.splitext(ds_yaml)[0]}.tds")
                        with open(tmp_ds_tds, "w", encoding="utf-8") as f:
                            f.write(ds_xml)
                        ds_res = validator.validate_file(tmp_ds_tds)
                        if not ds_res["valid"]:
                            schema_valid = False
                            schema_errors.extend([f"TDS [{ds_yaml}]: {e}" for e in ds_res.get("errors", [])])

        is_pass = not discrepancies and not has_thumbnails and schema_valid
        return {
            "status": "PASS" if is_pass else "FAIL",
            "files_checked": files_checked,
            "discrepancies": discrepancies,
            "thumbnails_stripped": not has_thumbnails,
            "schema_valid": schema_valid,
            "schema_errors": schema_errors,
            "bytes_original": os.path.getsize(filepath),
            "bytes_packed": len(packed_xml.encode("utf-8")),
        }
    except Exception as e:
        return {
            "status": "ERROR",
            "error": str(e),
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def scan_and_verify_capabilities(capabilities_base: str = "catalog/capabilities") -> Dict[str, Any]:
    categories = sorted([c for c in os.listdir(capabilities_base) if c.startswith("CAT-")])
    results = {}
    total_caps = 0
    passed_caps = 0
    missing_caps = 0
    failed_caps = 0

    print("=" * 80)
    print("Tableau Capabilities Goal Checker & Test Harness (Idempotence & XSD 2026)")
    print("=" * 80)

    with TableauSchemaValidator("2026_2") as validator:
        for cat in categories:
            cat_path = os.path.join(capabilities_base, cat)
            subfolders = sorted([sf for sf in os.listdir(cat_path) if os.path.isdir(os.path.join(cat_path, sf))])
            print(f"\n📂 [{cat}] ({len(subfolders)} capabilities)")

            for sf in subfolders:
                total_caps += 1
                sf_path = os.path.join(cat_path, sf)
                # Check for tac/original.twb or tac/original.tds first
                tac_orig_twb = os.path.join(sf_path, "tac", "original.twb")
                tac_orig_tds = os.path.join(sf_path, "tac", "original.tds")
                
                if os.path.exists(tac_orig_twb):
                    test_file = tac_orig_twb
                elif os.path.exists(tac_orig_tds):
                    test_file = tac_orig_tds
                else:
                    # Fallback to root test files
                    test_candidates = [
                        f for f in os.listdir(sf_path)
                        if f.endswith((".twb", ".tds", ".twbx", ".tdsx")) and not f.startswith("reconstructed.")
                    ]
                    if not test_candidates:
                        missing_caps += 1
                        status_str = "⚪ PENDING (No test file)"
                        results[f"{cat}/{sf}"] = {"status": "PENDING"}
                        print(f"  [{sf}] -> {status_str}")
                        continue
                    test_file = os.path.join(sf_path, test_candidates[0])

                res = verify_file(test_file, validator=validator)
                results[f"{cat}/{sf}"] = res
                if res["status"] == "PASS":
                    passed_caps += 1
                    status_str = f"🟢 PASS ({res['files_checked']} YAMLs, Idempotent, XSD Valid)"
                else:
                    failed_caps += 1
                    detail = res.get("error") or res.get("discrepancies") or res.get("schema_errors", [])[:2]
                    status_str = f"🔴 {res.get('status')} ({detail})"

                print(f"  [{sf}] -> {status_str}")

    print("\n" + "=" * 80)
    print(f"Goal Checker Summary: {passed_caps}/{total_caps} Verified | {missing_caps} Pending | {failed_caps} Failed")
    print("=" * 80)

    return {
        "total": total_caps,
        "passed": passed_caps,
        "pending": missing_caps,
        "failed": failed_caps,
        "details": results,
    }


if __name__ == "__main__":
    scan_and_verify_capabilities()
