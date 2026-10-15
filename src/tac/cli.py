"""Command-line interface for Tableau as Code (tac) toolkit."""

import argparse
import os
import sys
import xml.etree.ElementTree as ET
from typing import List, Optional

if __package__ is None or __package__ == "":
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from tac.decompiler import TableauDecompiler
    from tac.compiler import TableauCompiler
    from tac.archive_helper import ArchiveHelper
    from tac.xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from tac.validator import validate_spec_path
    from tac.logger import get_logger, configure_logging
else:
    from .decompiler import TableauDecompiler
    from .compiler import TableauCompiler
    from .archive_helper import ArchiveHelper
    from .xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from .yaml_codec import load_yaml
    from .validator import validate_spec_path
    from .logger import get_logger, configure_logging

logger = get_logger()


def main(args: List[str] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tac",
        description="Tableau as Code (tac): define Tableau data sources (.tds) as YAML, validate them, and compile them deterministically.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose progress logging")
    parser.add_argument("--debug", action="store_true", help="Enable detailed diagnostic debug logging (includes timestamps and line numbers)")
    parser.add_argument("--log-file", help="Path to write diagnostic log file for troubleshooting and error capture")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. Decompile
    decompile_parser = subparsers.add_parser("decompile", help="Decompile a .twb or .tds XML file into modular YAML specs")
    decompile_parser.add_argument("source", help="Path to input .twb or .tds XML file")
    decompile_parser.add_argument("output_dir", help="Directory where modular YAML specs will be written")
    decompile_parser.add_argument("--preserve-ids", action="store_true", help="Preserve internal Tableau XML IDs in calculations instead of human-friendly slugs")

    # 2. Compile
    compile_parser = subparsers.add_parser("compile", help="Compile modular YAML specs into a .twb or .tds XML file")
    compile_parser.add_argument("source", help="Directory containing modular YAML specs, or a single YAML datasource spec")
    compile_parser.add_argument("output_file", help="Path to destination .twb or .tds XML file")

    # 3. Unbundle (archive extraction)
    unbundle_parser = subparsers.add_parser("unbundle", help="Extract a packaged Tableau archive (.twbx/.tdsx) into XML and assets")
    unbundle_parser.add_argument("archive", help="Path to .twbx or .tdsx archive")
    unbundle_parser.add_argument("output_dir", help="Directory to extract raw XML and assets")

    # 4. Bundle (archive creation)
    bundle_parser = subparsers.add_parser("bundle", help="Package a Tableau XML file and assets into a .twbx or .tac archive")
    bundle_parser.add_argument("xml_file", help="Path to .twb or .tds XML file")
    bundle_parser.add_argument("output_archive", help="Path to target .twbx or .tac archive")
    bundle_parser.add_argument("--assets", help="Optional path to assets directory")

    # 4b. Bundle individual datasources
    bds_parser = subparsers.add_parser("bundle-datasources", help="Compile and bundle all datasources into separate .tdsx archives")
    bds_parser.add_argument("source", help="Directory containing modular YAML specs (e.g. datasources/*.yaml)")
    bds_parser.add_argument("output_dir", help="Target directory for output <ds>_reconstructed.tdsx archives")
    bds_parser.add_argument("--assets", help="Optional path to extracted assets directory")

    # 5. Clean command
    clean_parser = subparsers.add_parser("clean", help="Strip thumbnails and volatile window noise from a .twb in-place")
    clean_parser.add_argument("source", help="Path to .twb file to clean")
    clean_parser.add_argument("--output", "-o", help="Optional output path (defaults to overwriting source)")

    # 6. Diff command
    diff_parser = subparsers.add_parser("diff", help="Compare two decompiled workbook directories")
    diff_parser.add_argument("dir_a", help="First directory (base)")
    diff_parser.add_argument("dir_b", help="Second directory (target)")

    # 7. Validate command
    validate_parser = subparsers.add_parser("validate", help="Validate modular YAML specs for semantic and schema correctness")
    validate_parser.add_argument("path", help="Path to YAML file or directory of specs to validate")

    parsed_args = parser.parse_args(args)
    configure_logging(verbose=parsed_args.verbose, debug=parsed_args.debug, log_file=parsed_args.log_file)
    logger.debug("Executing command: %s", parsed_args.command)

    try:
        if parsed_args.command == "decompile":
            return cmd_decompile(parsed_args.source, parsed_args.output_dir, preserve_ids=parsed_args.preserve_ids)
        elif parsed_args.command == "compile":
            return cmd_compile(parsed_args.source, parsed_args.output_file)
        elif parsed_args.command == "unbundle":
            return cmd_unbundle(parsed_args.archive, parsed_args.output_dir)
        elif parsed_args.command == "bundle":
            return cmd_bundle(parsed_args.xml_file, parsed_args.output_archive, parsed_args.assets)
        elif parsed_args.command == "bundle-datasources":
            return cmd_bundle_datasources(parsed_args.source, parsed_args.output_dir, parsed_args.assets)
        elif parsed_args.command == "clean":
            return cmd_clean(parsed_args.source, parsed_args.output)
        elif parsed_args.command == "diff":
            return cmd_diff(parsed_args.dir_a, parsed_args.dir_b)
        elif parsed_args.command == "validate":
            return cmd_validate(parsed_args.path)
    except Exception as err:
        logger.debug("Command failed with exception", exc_info=True)
        print(f"Error: {err}", file=sys.stderr)
        return 1

    return 0


def cmd_decompile(source: str, output_dir: str, preserve_ids: bool = False) -> int:
    if not os.path.exists(source):
        print(f"Error: Source file '{source}' not found.", file=sys.stderr)
        return 1

    print(f"Decompiling {source} -> {output_dir}/")
    decompiler = TableauDecompiler.from_file(source, preserve_ids=preserve_ids)
    res = decompiler.decompile(output_dir)
    print(f"Successfully decompiled {len(res['files'])} modular specs ({res['type']}):")
    for f in res["files"]:
        print(f"  ✓ {f}")
    return 0


def cmd_compile(source: str, output_file: str) -> int:
    if not os.path.exists(source):
        print(f"Error: Source '{source}' not found.", file=sys.stderr)
        return 1

    if output_file.lower().endswith((".tdsx", ".twbx")):
        xml_ext = ".tds" if output_file.lower().endswith(".tdsx") else ".twb"
        print(
            f"Error: 'tac compile' generates Tableau XML ({xml_ext}).\n"
            f"To package into a compressed archive with assets ({output_file}), run:\n"
            f"  1. tac compile {source} <output{xml_ext}>\n"
            f"  2. tac bundle <output{xml_ext}> {output_file} [--assets <assets_dir>]",
            file=sys.stderr,
        )
        return 1

    print(f"Compiling {source} -> {output_file}")
    compiler = TableauCompiler(source)
    xml_content = compiler.compile()

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    print(f"Successfully generated {output_file} ({len(xml_content.encode('utf-8'))} bytes)")
    return 0


def cmd_unbundle(archive_path: str, output_dir: str) -> int:
    if not os.path.exists(archive_path):
        print(f"Error: Archive '{archive_path}' not found.", file=sys.stderr)
        return 1

    print(f"Unbundling archive {archive_path} -> {output_dir}/")
    res = ArchiveHelper.unbundle(archive_path, output_dir)
    print(f"Successfully extracted primary XML: {res['xml_path']} ({res['xml_type']})")
    if res["assets"]:
        print(f"Extracted {len(res['assets'])} asset files into {res['assets_dir']}/")
    return 0


def cmd_bundle(xml_file: str, output_archive: str, assets_dir: str = None) -> int:
    if not os.path.exists(xml_file):
        print(f"Error: Path '{xml_file}' not found.", file=sys.stderr)
        return 1

    # If source is a directory with multiple datasources, route to bundle_datasources
    if os.path.isdir(xml_file) and (os.path.isdir(os.path.join(xml_file, "datasources")) or os.path.isfile(os.path.join(xml_file, "datasource.yaml"))):
        return cmd_bundle_datasources(xml_file, output_archive, assets_dir=assets_dir)

    print(f"Bundling {xml_file} -> {output_archive}")
    archive_path = ArchiveHelper.bundle(xml_file, output_archive, assets_dir=assets_dir)
    print(f"Successfully created archive: {archive_path}")
    return 0


def cmd_bundle_datasources(source: str, output_dir: str, assets_dir: str = None) -> int:
    if not os.path.exists(source):
        print(f"Error: Source directory '{source}' not found.", file=sys.stderr)
        return 1

    print(f"Bundling individual datasources from {source} -> {output_dir}/")
    archives = ArchiveHelper.bundle_datasources(source, output_dir, assets_dir=assets_dir)
    print(f"Successfully generated {len(archives)} datasource archive(s):")
    for arc in archives:
        print(f"  ✓ {arc}")
    return 0


def cmd_clean(source: str, output: str = None) -> int:
    out_path = output or source
    with open(source, "r", encoding="utf-8") as f:
        root = ET.fromstring(f.read())

    stripped = strip_thumbnails(root)
    normalize_windows(root)
    clean_xml = to_canonical_xml_string(root)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(clean_xml)

    status = "stripped thumbnails & normalized windows" if stripped else "normalized windows"
    print(f"Cleaned {out_path} ({status})")
    return 0


def cmd_diff(dir_a: str, dir_b: str) -> int:
    print(f"Comparing {dir_a} vs {dir_b}:")
    diff_found = False

    # 1. Compare top-level specs (datasource.yaml, workbook.yaml)
    top_files = ["datasource.yaml", "workbook.yaml"]
    for tf in top_files:
        fa_path = os.path.join(dir_a, tf)
        fb_path = os.path.join(dir_b, tf)
        exists_a = os.path.isfile(fa_path)
        exists_b = os.path.isfile(fb_path)
        if exists_a and not exists_b:
            diff_found = True
            print(f"  - Removed {tf}")
        elif not exists_a and exists_b:
            diff_found = True
            print(f"  + Added {tf}")
        elif exists_a and exists_b:
            with open(fa_path, "r", encoding="utf-8") as fa, open(fb_path, "r", encoding="utf-8") as fb:
                if fa.read() != fb.read():
                    diff_found = True
                    print(f"  ~ Modified {tf}")

    # 2. Scan modular subdirectories (datasources, worksheets, dashboards)
    categories = ["datasources", "worksheets", "dashboards"]
    for cat in categories:
        path_a = os.path.join(dir_a, cat)
        path_b = os.path.join(dir_b, cat)
        files_a = set(os.listdir(path_a)) if os.path.exists(path_a) else set()
        files_b = set(os.listdir(path_b)) if os.path.exists(path_b) else set()

        added = files_b - files_a
        removed = files_a - files_b
        common = files_a & files_b

        for f in added:
            diff_found = True
            print(f"  + Added {cat}/{f}")
        for f in removed:
            diff_found = True
            print(f"  - Removed {cat}/{f}")
        for f in common:
            with open(os.path.join(path_a, f), "r") as fa, open(os.path.join(path_b, f), "r") as fb:
                content_a = fa.read()
                content_b = fb.read()
                if content_a != content_b:
                    diff_found = True
                    print(f"  ~ Modified {cat}/{f}")

    if not diff_found:
        print("  Identical modular components. No diff detected.")
    return 0


def cmd_validate(path: str) -> int:
    results = validate_spec_path(path)
    total_errors = 0
    total_files = len(results)

    print(f"Validating {path} ({total_files} file(s) checked):")
    for f_path, errs in results.items():
        if not errs:
            print(f"  ✓ {f_path}: VALID")
        else:
            total_errors += len(errs)
            print(f"  ✗ {f_path}: {len(errs)} error(s)")
            for e in errs:
                print(f"      - {e}")

    if total_errors > 0:
        print(f"\nValidation failed with {total_errors} error(s).", file=sys.stderr)
        return 1
    print("\nAll specs passed validation successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

