#!/usr/bin/env python3
"""Run and inspect capabilities in isolated run directories.

Decompiles capabilities into clean YAML specs, reconstructs workbooks
and bundled datasources, and preserves relative symlinks to original files.

Usage:
    python3 scripts/run_capabilities.py CAT-01-03
    python3 scripts/run_capabilities.py CAT-01-DATASOURCES
    python3 scripts/run_capabilities.py --all
    python3 scripts/run_capabilities.py --list
"""

import argparse
import datetime
import json
import os
import shutil
import sys
from typing import Dict, Any, List, Optional

# Ensure src is in python path
sys.path.insert(0, os.path.abspath("src"))
sys.path.insert(0, os.path.abspath("."))

from tac.decompiler import TableauDecompiler
from tac.compiler import TableauCompiler
from tac.archive_helper import ArchiveHelper
from scripts.validate_tableau_schema import TableauSchemaValidator, validate_desktop_compatibility


CAPABILITIES_ROOT = os.path.abspath("catalog/capabilities")
RUNS_ROOT = os.path.join(CAPABILITIES_ROOT, "runs")


def discover_capabilities() -> List[Dict[str, str]]:
    """Scan catalog/capabilities for capability suites containing original test files."""
    results = []
    if not os.path.isdir(CAPABILITIES_ROOT):
        return results

    for suite in sorted(os.listdir(CAPABILITIES_ROOT)):
        suite_path = os.path.join(CAPABILITIES_ROOT, suite)
        if not os.path.isdir(suite_path) or suite in ("runs", ".DS_Store"):
            continue
        for cap in sorted(os.listdir(suite_path)):
            cap_path = os.path.join(suite_path, cap)
            if not os.path.isdir(cap_path):
                continue
            orig_files = [
                f for f in sorted(os.listdir(cap_path))
                if f.endswith((".twb", ".twbx", ".tds", ".tdsx"))
                and not f.startswith("reconstructed.")
                and not f.endswith("_reconstructed.tdsx")
            ]
            if orig_files:
                results.append({
                    "suite": suite,
                    "cap": cap,
                    "dir": cap_path,
                    "orig_file": orig_files[0],
                    "orig_path": os.path.join(cap_path, orig_files[0]),
                    "id": f"{suite}/{cap}",
                })
    return results


def match_capability(query: str, caps: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Match capabilities by suite/cap ID, shorthand (e.g. CAT-01-03), or partial name."""
    q = query.lower().strip()
    matched = []
    for c in caps:
        suite = c["suite"].lower()
        cap = c["cap"].lower()
        full_id = c["id"].lower()

        # Exact or partial match
        if q in full_id or q in suite or q in cap:
            matched.append(c)
            continue

        # Handle shorthands like CAT-01-03 -> CAT-01 and 03
        parts = q.replace("_", "-").split("-")
        if len(parts) >= 3 and parts[0] == "cat":
            suite_prefix = f"cat-{parts[1]}"
            cap_prefix = parts[2]
            if suite_prefix in suite and cap.startswith(cap_prefix):
                matched.append(c)
    return matched


def execute_capability_run(
    cap_info: Dict[str, str],
    target_dir: str,
    validator: Optional[TableauSchemaValidator] = None,
    create_symlinks: bool = True,
) -> Dict[str, Any]:
    """Execute decompile, bundle, reconstruct, and validation for a single capability."""
    os.makedirs(target_dir, exist_ok=True)
    orig_path = cap_info["orig_path"]
    orig_ext = os.path.splitext(orig_path)[1]

    # 1. Symlink to original file
    symlink_name = f"original{orig_ext}"
    symlink_path = os.path.join(target_dir, symlink_name)
    if create_symlinks:
        if os.path.lexists(symlink_path):
            os.remove(symlink_path)
        rel_target = os.path.relpath(orig_path, target_dir)
        try:
            os.symlink(rel_target, symlink_path)
        except OSError as e:
            # Fallback to copy if symlinks not permitted
            shutil.copy2(orig_path, symlink_path)

    # 2. Decompile into spec/
    spec_dir = os.path.join(target_dir, "spec")
    if os.path.exists(spec_dir):
        shutil.rmtree(spec_dir)

    decompiler = TableauDecompiler.from_file(orig_path)
    decompile_res = decompiler.decompile(spec_dir)
    spec_files = decompile_res.get("files", [])

    # 3. Reconstruct artifacts
    generated_files = []
    bundled_datasources = []
    schema_valid = True
    schema_errors = []

    is_workbook = orig_ext in (".twb", ".twbx")
    if is_workbook:
        # Compile reconstructed.twb
        compiler = TableauCompiler(spec_dir)
        recon_xml = compiler.compile()
        recon_twb_path = os.path.join(target_dir, "reconstructed.twb")
        with open(recon_twb_path, "w", encoding="utf-8") as f:
            f.write(recon_xml)
        generated_files.append(recon_twb_path)

        # Validate against schema
        if validator:
            val_res = validator.validate_file(recon_twb_path)
            if not val_res["valid"]:
                schema_valid = False
                schema_errors.extend(val_res.get("errors", []))

        # Bundle reconstructed.twbx if packaged
        if orig_ext == ".twbx":
            recon_twbx_path = os.path.join(target_dir, "reconstructed.twbx")
            assets_dir = os.path.join(spec_dir, "assets")
            ArchiveHelper.bundle(recon_twb_path, recon_twbx_path, assets_dir if os.path.exists(assets_dir) else None)
            generated_files.append(recon_twbx_path)

        # Bundle individual standalone datasources (.tdsx)
        bundled_dir = os.path.join(target_dir, "bundled_datasources")
        if os.path.exists(bundled_dir):
            shutil.rmtree(bundled_dir)
        ds_specs = os.path.join(spec_dir, "datasources")
        if os.path.isdir(ds_specs):
            bundled_datasources = ArchiveHelper.bundle_datasources(spec_dir, bundled_dir)
            generated_files.extend(bundled_datasources)

            # Validate desktop compatibility on all bundled datasources
            for b in bundled_datasources:
                compat_errs = validate_desktop_compatibility(b)
                if compat_errs:
                    schema_valid = False
                    schema_errors.extend([f"{os.path.basename(b)}: {e}" for e in compat_errs])
    else:
        # Standalone datasource (.tds / .tdsx)
        compiler = TableauCompiler(spec_dir)
        recon_xml = compiler.compile()
        recon_tds_path = os.path.join(target_dir, "reconstructed.tds")
        with open(recon_tds_path, "w", encoding="utf-8") as f:
            f.write(recon_xml)
        generated_files.append(recon_tds_path)

        if validator:
            val_res = validator.validate_file(recon_tds_path)
            if not val_res["valid"]:
                schema_valid = False
                schema_errors.extend(val_res.get("errors", []))

        if orig_ext == ".tdsx":
            recon_tdsx_path = os.path.join(target_dir, "reconstructed.tdsx")
            assets_dir = os.path.join(spec_dir, "assets")
            ArchiveHelper.bundle(recon_tds_path, recon_tdsx_path, assets_dir if os.path.exists(assets_dir) else None)
            generated_files.append(recon_tdsx_path)

    # 4. Write manifest summary
    manifest = {
        "capability": cap_info["id"],
        "timestamp": datetime.datetime.now().isoformat(),
        "original_file": orig_path,
        "symlink": symlink_name,
        "status": "PASS" if schema_valid else "FAIL",
        "spec_files_count": len(spec_files),
        "bundled_datasources": [os.path.basename(b) for b in bundled_datasources],
        "generated_files": [os.path.basename(f) for f in generated_files],
        "schema_valid": schema_valid,
        "schema_errors": schema_errors[:10],
    }
    with open(os.path.join(target_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    return manifest


def main():
    parser = argparse.ArgumentParser(description="Run and inspect capability suites in dedicated run folders")
    parser.add_argument("target", nargs="?", default=None, help="Capability ID, suite, or shorthand (e.g. CAT-01-03, CAT-01)")
    parser.add_argument("--all", action="store_true", help="Run all available capabilities")
    parser.add_argument("--run-name", default=None, help="Name for the run folder (defaults to run_YYYYMMDD_HHMMSS)")
    parser.add_argument("--list", action="store_true", help="List all available capabilities and exit")
    parser.add_argument("--no-validate", action="store_true", help="Skip official Tableau schema validation")

    args = parser.parse_args()
    all_caps = discover_capabilities()

    if args.list:
        print(f"Available Capabilities ({len(all_caps)} total):")
        for c in all_caps:
            print(f"  • {c['id']:55} -> {c['orig_file']}")
        return

    if not args.target and not args.all:
        parser.print_help()
        print("\nTip: Run 'python3 scripts/run_capabilities.py CAT-01-03' or '--all'")
        return

    if args.all:
        selected_caps = all_caps
    else:
        selected_caps = match_capability(args.target, all_caps)
        if not selected_caps:
            print(f"❌ Error: No capability matched query '{args.target}'. Run with --list to see options.")
            sys.exit(1)

    # Determine run directory
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = args.run_name or f"run_{timestamp}"
    run_dir = os.path.join(RUNS_ROOT, run_name)
    os.makedirs(run_dir, exist_ok=True)

    print(f"🚀 Executing run '{run_name}' for {len(selected_caps)} capability suite(s)...")
    print(f"📁 Destination: {run_dir}")
    print("=" * 80)

    validator = None if args.no_validate else TableauSchemaValidator()
    results = []

    try:
        for idx, cap in enumerate(selected_caps, 1):
            cap_runs_dir = os.path.join(cap["dir"], "runs")
            cap_dest = os.path.join(cap_runs_dir, run_name)
            manifest = execute_capability_run(cap, cap_dest, validator=validator)

            # Update latest symlink inside this capability's runs/ directory
            cap_latest_link = os.path.join(cap_runs_dir, "latest")
            if os.path.lexists(cap_latest_link):
                os.remove(cap_latest_link)
            try:
                os.symlink(run_name, cap_latest_link)
            except OSError:
                pass

            # Also mirror or symlink into global run_dir for batch convenience
            global_cap_dest = os.path.join(run_dir, cap["suite"], cap["cap"])
            os.makedirs(os.path.dirname(global_cap_dest), exist_ok=True)
            if os.path.lexists(global_cap_dest):
                os.remove(global_cap_dest)
            try:
                rel_to_cap = os.path.relpath(cap_dest, os.path.dirname(global_cap_dest))
                os.symlink(rel_to_cap, global_cap_dest)
            except OSError:
                pass

            status_icon = "🟢" if manifest["status"] == "PASS" else "🔴"
            print(f"[{idx:02d}/{len(selected_caps):02d}] {status_icon} {cap['id']}")
            print(f"       Path:     {cap['dir']}/runs/latest/")
            print(f"       Original: {manifest['symlink']} (symlinked to original)")
            print(f"       Spec:     {manifest['spec_files_count']} YAML file(s) in spec/")
            if manifest["bundled_datasources"]:
                print(f"       Datasources: {len(manifest['bundled_datasources'])} bundled in bundled_datasources/")
            if not manifest["schema_valid"]:
                print(f"       ⚠️ Schema Errors: {len(manifest['schema_errors'])} detected")
            results.append(manifest)
    finally:
        if validator:
            validator.__exit__(None, None, None)

    # Update global latest symlink
    latest_link = os.path.join(RUNS_ROOT, "latest")
    if os.path.lexists(latest_link):
        os.remove(latest_link)
    try:
        os.symlink(run_name, latest_link)
    except OSError:
        pass

    passed = sum(1 for r in results if r["status"] == "PASS")
    print("=" * 80)
    print(f"Summary: {passed}/{len(results)} Passed!")
    print(f"👉 Each capability now has its run artifacts at: <capability>/runs/latest/")
    print(f"👉 Combined run also accessible at: {os.path.join(RUNS_ROOT, 'latest')}/")
    print("=" * 80)


if __name__ == "__main__":
    main()
