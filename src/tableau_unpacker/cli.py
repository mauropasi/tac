"""Command-line interface for Tableau Unpacker & BI as Code toolkit."""

import argparse
import os
import sys
import xml.etree.ElementTree as ET
from typing import List

if __package__ is None or __package__ == "":
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from tableau_unpacker.unpacker import TableauUnpacker, TableauDeconstructor
    from tableau_unpacker.packer import TableauPacker, TableauReconstructor
    from tableau_unpacker.archive_helper import ArchiveHelper
    from tableau_unpacker.xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from tableau_unpacker.yaml_codec import load_yaml
else:
    from .unpacker import TableauUnpacker, TableauDeconstructor
    from .packer import TableauPacker, TableauReconstructor
    from .archive_helper import ArchiveHelper
    from .xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from .yaml_codec import load_yaml


def main(args: List[str] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tabpack",
        description="Tableau as Code: BI as Code toolkit for Tableau Workbooks (.twb) and Datasources (.tds)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. Deconstruct (alias: unpack)
    deconstruct_parser = subparsers.add_parser("deconstruct", aliases=["unpack"], help="Deconstruct a .twb or .tds XML file into modular YAML specs")
    deconstruct_parser.add_argument("source", help="Path to input .twb or .tds XML file")
    deconstruct_parser.add_argument("output_dir", help="Directory where modular YAML specs will be written")

    # 2. Reconstruct (alias: pack)
    reconstruct_parser = subparsers.add_parser("reconstruct", aliases=["pack"], help="Reconstruct modular YAML specs back into a .twb or .tds XML file")
    reconstruct_parser.add_argument("source_dir", help="Directory containing modular YAML specs")
    reconstruct_parser.add_argument("output_file", help="Path to destination .twb or .tds XML file")

    # 3. Unbundle (archive extraction)
    unbundle_parser = subparsers.add_parser("unbundle", help="Extract a packaged Tableau archive (.twbx/.tdsx) into XML and assets")
    unbundle_parser.add_argument("archive", help="Path to .twbx or .tdsx archive")
    unbundle_parser.add_argument("output_dir", help="Directory to extract raw XML and assets")

    # 4. Bundle (archive creation)
    bundle_parser = subparsers.add_parser("bundle", help="Package a Tableau XML file and assets into a .twbx or .tac archive")
    bundle_parser.add_argument("xml_file", help="Path to .twb or .tds XML file")
    bundle_parser.add_argument("output_archive", help="Path to target .twbx or .tac archive")
    bundle_parser.add_argument("--assets", help="Optional path to assets directory")

    # 5. Clean command
    clean_parser = subparsers.add_parser("clean", help="Strip thumbnails and volatile window noise from a .twb in-place")
    clean_parser.add_argument("source", help="Path to .twb file to clean")
    clean_parser.add_argument("--output", "-o", help="Optional output path (defaults to overwriting source)")

    # 6. Diff command
    diff_parser = subparsers.add_parser("diff", help="Compare two deconstructed workbook directories")
    diff_parser.add_argument("dir_a", help="First directory (base)")
    diff_parser.add_argument("dir_b", help="Second directory (target)")

    parsed_args = parser.parse_args(args)

    if parsed_args.command in ("deconstruct", "unpack"):
        return cmd_deconstruct(parsed_args.source, parsed_args.output_dir)
    elif parsed_args.command in ("reconstruct", "pack"):
        return cmd_reconstruct(parsed_args.source_dir, parsed_args.output_file)
    elif parsed_args.command == "unbundle":
        return cmd_unbundle(parsed_args.archive, parsed_args.output_dir)
    elif parsed_args.command == "bundle":
        return cmd_bundle(parsed_args.xml_file, parsed_args.output_archive, parsed_args.assets)
    elif parsed_args.command == "clean":
        return cmd_clean(parsed_args.source, parsed_args.output)
    elif parsed_args.command == "diff":
        return cmd_diff(parsed_args.dir_a, parsed_args.dir_b)

    return 0


def cmd_deconstruct(source: str, output_dir: str) -> int:
    if not os.path.exists(source):
        print(f"Error: Source file '{source}' not found.", file=sys.stderr)
        return 1

    print(f"Deconstructing {source} -> {output_dir}/")
    deconstructor = TableauDeconstructor.from_file(source)
    res = deconstructor.deconstruct(output_dir)
    print(f"Successfully deconstructed {len(res['files'])} modular specs ({res['type']}):")
    for f in res["files"]:
        print(f"  ✓ {f}")
    return 0


cmd_unpack = cmd_deconstruct


def cmd_reconstruct(source_dir: str, output_file: str) -> int:
    if not os.path.isdir(source_dir):
        print(f"Error: Directory '{source_dir}' not found.", file=sys.stderr)
        return 1

    print(f"Reconstructing {source_dir}/ -> {output_file}")
    reconstructor = TableauReconstructor(source_dir)
    xml_content = reconstructor.reconstruct()

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    print(f"Successfully generated {output_file} ({len(xml_content.encode('utf-8'))} bytes)")
    return 0


cmd_pack = cmd_reconstruct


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
        print(f"Error: XML file '{xml_file}' not found.", file=sys.stderr)
        return 1

    print(f"Bundling {xml_file} -> {output_archive}")
    archive_path = ArchiveHelper.bundle(xml_file, output_archive, assets_dir=assets_dir)
    print(f"Successfully created archive: {archive_path}")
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
    # Scan worksheets, datasources, calculations
    categories = ["datasources", "worksheets", "dashboards"]
    diff_found = False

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


if __name__ == "__main__":
    sys.exit(main())
