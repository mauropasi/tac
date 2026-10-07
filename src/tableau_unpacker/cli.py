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
    from tableau_unpacker.unpacker import TableauUnpacker
    from tableau_unpacker.packer import TableauPacker
    from tableau_unpacker.xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from tableau_unpacker.yaml_codec import load_yaml
else:
    from .unpacker import TableauUnpacker
    from .packer import TableauPacker
    from .xml_normalizer import strip_thumbnails, normalize_windows, to_canonical_xml_string
    from .yaml_codec import load_yaml


def main(args: List[str] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tabpack",
        description="Tableau Unpacker: BI as Code toolkit for Tableau Workbooks (.twb) and Datasources (.tds)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. Unpack command
    unpack_parser = subparsers.add_parser("unpack", help="Unpack a .twb or .tds file into modular YAML specs")
    unpack_parser.add_argument("source", help="Path to input .twb or .tds file")
    unpack_parser.add_argument("output_dir", help="Directory where modular YAML files will be written")

    # 2. Pack command
    pack_parser = subparsers.add_parser("pack", help="Recompile modular YAML specs into a .twb or .tds file")
    pack_parser.add_argument("source_dir", help="Directory containing modular YAML files")
    pack_parser.add_argument("output_file", help="Path to destination .twb or .tds file")

    # 3. Clean command
    clean_parser = subparsers.add_parser("clean", help="Strip thumbnails and volatile window noise from a .twb in-place")
    clean_parser.add_argument("source", help="Path to .twb file to clean")
    clean_parser.add_argument("--output", "-o", help="Optional output path (defaults to overwriting source)")

    # 4. Diff command
    diff_parser = subparsers.add_parser("diff", help="Compare two unpacked workbook directories")
    diff_parser.add_argument("dir_a", help="First directory (base)")
    diff_parser.add_argument("dir_b", help="Second directory (target)")

    parsed_args = parser.parse_args(args)

    if parsed_args.command == "unpack":
        return cmd_unpack(parsed_args.source, parsed_args.output_dir)
    elif parsed_args.command == "pack":
        return cmd_pack(parsed_args.source_dir, parsed_args.output_file)
    elif parsed_args.command == "clean":
        return cmd_clean(parsed_args.source, parsed_args.output)
    elif parsed_args.command == "diff":
        return cmd_diff(parsed_args.dir_a, parsed_args.dir_b)

    return 0


def cmd_unpack(source: str, output_dir: str) -> int:
    if not os.path.exists(source):
        print(f"Error: Source file '{source}' not found.", file=sys.stderr)
        return 1

    print(f"Unpacking {source} -> {output_dir}/")
    unpacker = TableauUnpacker.from_file(source)
    res = unpacker.unpack(output_dir)
    print(f"Successfully unpacked {len(res['files'])} modular artifacts ({res['type']}):")
    for f in res["files"]:
        print(f"  ✓ {f}")
    return 0


def cmd_pack(source_dir: str, output_file: str) -> int:
    if not os.path.isdir(source_dir):
        print(f"Error: Directory '{source_dir}' not found.", file=sys.stderr)
        return 1

    print(f"Compiling {source_dir}/ -> {output_file}")
    packer = TableauPacker(source_dir)
    xml_content = packer.pack()

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    print(f"Successfully generated {output_file} ({len(xml_content.encode('utf-8'))} bytes)")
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
