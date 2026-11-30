"""Command-line interface for Tableau as Code (tac)."""

import argparse
import os
import sys
from typing import List, Optional

from .decompiler import TableauDecompiler, DatasourceDecompiler
from .compiler import TableauCompiler, DatasourceCompiler
from .bundler import ArchiveHelper
from .dsl.validator import validate_spec_path
from .utils.logger import get_logger, configure_logging

logger = get_logger()


def main(args: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tac",
        description="Tableau as Code (tac): define Tableau data sources (.tds) as YAML, validate them, and compile them deterministically.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose progress logging")
    parser.add_argument("--debug", action="store_true", help="Enable detailed diagnostic debug logging (includes timestamps and line numbers)")
    parser.add_argument("--log-file", help="Path to write diagnostic log file for troubleshooting and error capture")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. Validate
    init_parser = subparsers.add_parser("init", help="Scaffold a new datasource YAML spec")
    init_parser.add_argument("name", help="Datasource name / output directory (or .yaml file with --single)")
    init_parser.add_argument("--single", action="store_true", help="Create a single-file YAML spec instead of sources.yaml + semantics.yaml")

    validate_parser = subparsers.add_parser("validate", help="Validate YAML datasource specs for semantic and schema correctness")
    validate_parser.add_argument("path", help="Path to YAML spec file or directory of specs to validate")

    # 2. Compile
    compile_parser = subparsers.add_parser("compile", help="Compile a YAML datasource spec (or spec directory) into a deterministic .tds file")
    compile_parser.add_argument("source", help="Path to YAML datasource spec file or modular spec directory")
    compile_parser.add_argument("output_file", help="Path to destination .tds XML file")

    # 3. Decompile (migration / cold-start helper)
    decompile_parser = subparsers.add_parser("decompile", help="Bootstrap YAML specs from an existing .tds or .tdsx file")
    decompile_parser.add_argument("source", help="Path to existing .tds or .tdsx file")
    decompile_parser.add_argument("output_dir", help="Directory where YAML specs will be written")
    decompile_parser.add_argument("--preserve-ids", action="store_true", help="Preserve internal Tableau XML IDs on calculations for downstream workbook compatibility")
    decompile_parser.add_argument("--single", action="store_true", help="Emit a single datasource.yaml instead of sources.yaml + semantics.yaml")

    # 4. Bundle (archive creation)
    bundle_parser = subparsers.add_parser("bundle", help="Package a compiled .tds XML file and local assets into a .tdsx archive")
    bundle_parser.add_argument("xml_file", help="Path to .tds XML file")
    bundle_parser.add_argument("output_archive", help="Path to target .tdsx archive")
    bundle_parser.add_argument("--assets", help="Optional path to local assets directory (e.g. Data/Extracts/*.hyper)")

    # 5. Unbundle (archive extraction)
    unbundle_parser = subparsers.add_parser("unbundle", help="Extract a packaged Tableau archive (.tdsx) into XML and assets/")
    unbundle_parser.add_argument("archive", help="Path to .tdsx archive")
    unbundle_parser.add_argument("output_dir", help="Directory to extract raw XML and assets")

    parsed_args = parser.parse_args(args)
    configure_logging(verbose=parsed_args.verbose, debug=parsed_args.debug, log_file=parsed_args.log_file)
    logger.debug("Executing command: %s", parsed_args.command)

    try:
        if parsed_args.command == "init":
            return cmd_init(parsed_args.name, single=parsed_args.single)
        elif parsed_args.command == "validate":
            return cmd_validate(parsed_args.path)
        elif parsed_args.command == "compile":
            return cmd_compile(parsed_args.source, parsed_args.output_file)
        elif parsed_args.command == "decompile":
            return cmd_decompile(parsed_args.source, parsed_args.output_dir, preserve_ids=parsed_args.preserve_ids, single=parsed_args.single)
        elif parsed_args.command == "bundle":
            return cmd_bundle(parsed_args.xml_file, parsed_args.output_archive, parsed_args.assets)
        elif parsed_args.command == "unbundle":
            return cmd_unbundle(parsed_args.archive, parsed_args.output_dir)
    except Exception as err:
        logger.debug("Command failed with exception", exc_info=True)
        print(f"Error: {err}", file=sys.stderr)
        return 1

    return 0


def cmd_validate(path: str) -> int:
    from .dsl.validator import validate_datasource
    from .decompiler import WorkbookDecompiler, ir_to_dsl

    lower_path = path.lower()
    if lower_path.endswith((".tds", ".tdsx")):
        try:
            data = DatasourceDecompiler.from_file(path).to_dict()
            results = {path: validate_datasource(data)}
        except Exception as e:
            results = {path: [f"Failed to decompile/validate .tds: {e}"]}
    elif lower_path.endswith((".twb", ".twbx")):
        try:
            wb_ir = WorkbookDecompiler.from_file(path).to_ir()
            errs: List[str] = []
            workbook_params = {}
            if wb_ir.parameters_data:
                workbook_params = wb_ir.parameters_data.get("parameters", {})
                errs.extend(validate_datasource(wb_ir.parameters_data))
            for ds_ir in wb_ir.datasources:
                ds_data = ir_to_dsl(ds_ir, workbook_params=workbook_params)
                errs.extend(validate_datasource(ds_data))
            results = {path: errs}
        except Exception as e:
            results = {path: [f"Failed to decompile/validate .twb: {e}"]}
    else:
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


def cmd_init(name: str, single: bool = False) -> int:
    from .utils.naming import slugify

    ds_slug = slugify(os.path.basename(name.rstrip("/")))
    if single:
        out_path = name if name.endswith(".yaml") else f"{name}.yaml"
        if os.path.exists(out_path):
            print(f"Error: '{out_path}' already exists.", file=sys.stderr)
            return 1
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(
                f"name: {ds_slug}\n"
                "version: \"18.1\"\n"
                "connection:\n"
                "  type: snowflake\n"
                "  server: account.snowflakecomputing.com\n"
                "  database: ANALYTICS\n"
                "  schema: MARTS\n"
                "  warehouse: REPORTING_WH\n"
                "tables:\n"
                "  main:\n"
                "    model: fct_example\n"
                "models:\n"
                "  fct_example:\n"
                "    type: source_table\n"
                "    table_name: fct_example\n"
                "columns:\n"
                "  id:\n"
                "    data_type: string\n"
                "    role: dimension\n"
            )
        print(f"Initialized {out_path}")
        return 0

    if os.path.exists(name):
        print(f"Error: '{name}' already exists.", file=sys.stderr)
        return 1
    os.makedirs(name, exist_ok=True)
    sources_path = os.path.join(name, "sources.yaml")
    sem_path = os.path.join(name, "semantics.yaml")
    with open(sources_path, "w", encoding="utf-8") as f:
        f.write(
            "connections:\n"
            "  main:\n"
            "    type: snowflake\n"
            "    server: account.snowflakecomputing.com\n"
            "    database: ANALYTICS\n"
            "    schema: MARTS\n"
            "    warehouse: REPORTING_WH\n"
            "models:\n"
            "  fct_example:\n"
            "    type: source_table\n"
            "    table_name: fct_example\n"
        )
    with open(sem_path, "w", encoding="utf-8") as f:
        f.write(
            f"name: {ds_slug}\n"
            "version: \"18.1\"\n"
            "tables:\n"
            "  main:\n"
            "    model: fct_example\n"
            "columns:\n"
            "  id:\n"
            "    data_type: string\n"
            "    role: dimension\n"
        )
    print(f"Initialized {name}/ (sources.yaml + semantics.yaml)")
    return 0


def cmd_decompile(source: str, output_dir: str, preserve_ids: bool = False, single: bool = False) -> int:
    if not os.path.exists(source):
        print(f"Error: Source file '{source}' not found.", file=sys.stderr)
        return 1

    print(f"Decompiling {source} -> {output_dir}/")
    decompiler = TableauDecompiler.from_file(source, preserve_ids=preserve_ids)
    res = decompiler.decompile(output_dir, single=single) if isinstance(decompiler, DatasourceDecompiler) else decompiler.decompile(output_dir)
    print(f"Successfully decompiled {len(res['files'])} spec(s) ({res['type']}):")
    for f in res["files"]:
        print(f"  ✓ {f}")
    return 0


def cmd_bundle(xml_file: str, output_archive: str, assets_dir: Optional[str] = None) -> int:
    if not os.path.exists(xml_file):
        print(f"Error: Path '{xml_file}' not found.", file=sys.stderr)
        return 1

    print(f"Bundling {xml_file} -> {output_archive}")
    archive_path = ArchiveHelper.bundle(xml_file, output_archive, assets_dir=assets_dir)
    print(f"Successfully created archive: {archive_path}")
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


if __name__ == "__main__":
    sys.exit(main())
