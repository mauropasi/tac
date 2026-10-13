"""Comprehensive test suite for Tableau as Code (tac) compiler and decompiler."""

import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tac import TableauDecompiler, TableauCompiler
from tac.xml_normalizer import strip_thumbnails, normalize_windows
from tac.yaml_codec import dump_yaml, load_yaml
from tac.cli import main as cli_main


class TestTac(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.sample_twb = os.path.abspath("examples/sample_superstore.twb")
        self.sample_tds = os.path.abspath("examples/sample_datasource.tds")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_decompile_workbook(self):
        """Verify that decompiling a .twb decomposes it into the expected modular YAML specs."""
        decompiled_dir = os.path.join(self.test_dir, "decompiled_superstore")
        decompiler = TableauDecompiler.from_file(self.sample_twb)
        res = decompiler.decompile(decompiled_dir)

        self.assertEqual(res["type"], "workbook")
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "workbook.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "datasources", "superstore_analytics.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "datasources", "parameters.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "worksheets", "sales_by_region.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "worksheets", "profit_overview.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_dir, "dashboards", "executive_summary.yaml")))

        # Verify content of calculations
        with open(os.path.join(decompiled_dir, "datasources", "superstore_analytics.yaml")) as f:
            ds_data = load_yaml(f.read())
            self.assertEqual(ds_data["caption"], "Superstore Analytics")
            if isinstance(ds_data["calculations"], dict):
                calcs = {c.get("name", k): c for k, c in ds_data["calculations"].items()}
            else:
                calcs = {c.get("caption", c.get("name")): c for c in ds_data["calculations"]}
            self.assertIn("Profit Ratio", calcs)
            self.assertEqual(calcs["Profit Ratio"]["formula"], "SUM([profit]) / SUM([sales])")

        # Verify parameters
        with open(os.path.join(decompiled_dir, "datasources", "parameters.yaml")) as f:
            p_data = load_yaml(f.read())
            self.assertEqual(len(p_data["parameters"]), 1)
            self.assertEqual(p_data["parameters"][0]["caption"], "Growth Target")

        # Verify worksheet shelves and marks
        with open(os.path.join(decompiled_dir, "worksheets", "sales_by_region.yaml")) as f:
            ws_data = load_yaml(f.read())
            self.assertEqual(ws_data["mark"], "bar")
            self.assertEqual(ws_data["rows"], "[federated.0superstore].[sum:sales:qk]")
            self.assertEqual(ws_data["cols"], "[federated.0superstore].[none:region:nk]")
            self.assertIn("color", ws_data["encodings"])

    def test_compile_workbook(self):
        """Verify that compiling modular YAML specs creates a valid, clean .twb XML."""
        decompiled_dir = os.path.join(self.test_dir, "decompiled_superstore")
        TableauDecompiler.from_file(self.sample_twb).decompile(decompiled_dir)

        compiler = TableauCompiler(decompiled_dir)
        xml_str = compiler.compile()

        # Parse generated XML
        root = ET.fromstring(xml_str)
        self.assertEqual(root.tag, "workbook")
        self.assertIsNone(root.find("thumbnails"), "Thumbnails must be stripped in clean build")
        self.assertIsNotNone(root.find("datasources"))
        self.assertIsNotNone(root.find("worksheets"))
        self.assertIsNotNone(root.find("dashboards"))
        self.assertIsNotNone(root.find("windows"))

        # Verify worksheets exist in compiled XML
        sheets = root.find("worksheets").findall("worksheet")
        self.assertEqual(len(sheets), 2)
        sheet_names = {s.get("name") for s in sheets}
        self.assertIn("Sales by Region", sheet_names)
        self.assertIn("Profit Overview", sheet_names)

        # Verify dashboard exists
        dash = root.find("dashboards").find("dashboard")
        self.assertEqual(dash.get("name"), "Executive Summary")

    def test_roundtrip_idempotence(self):
        """Verify that decompile -> compile -> decompile produces 100% identical modular YAML specs."""
        decompiled_1 = os.path.join(self.test_dir, "decompiled_1")
        compiled_twb = os.path.join(self.test_dir, "recompiled.twb")
        decompiled_2 = os.path.join(self.test_dir, "decompiled_2")

        # Cycle 1: Source -> Decompile 1
        TableauDecompiler.from_file(self.sample_twb).decompile(decompiled_1)

        # Cycle 2: Decompile 1 -> Compile -> Compiled TWB
        recompiled_xml = TableauCompiler(decompiled_1).compile()
        with open(compiled_twb, "w", encoding="utf-8") as f:
            f.write(recompiled_xml)

        # Cycle 3: Compiled TWB -> Decompile 2
        TableauDecompiler.from_file(compiled_twb).decompile(decompiled_2)

        # Compare directories
        for root_dir, dirs, files in os.walk(decompiled_1):
            rel_dir = os.path.relpath(root_dir, decompiled_1)
            target_dir = os.path.join(decompiled_2, rel_dir)
            for fname in files:
                f1_path = os.path.join(root_dir, fname)
                f2_path = os.path.join(target_dir, fname)
                self.assertTrue(os.path.exists(f2_path), f"Missing file in cycle 2: {fname}")
                with open(f1_path, "r") as f1, open(f2_path, "r") as f2:
                    content1 = f1.read()
                    content2 = f2.read()
                    self.assertEqual(content1, content2, f"Discrepancy found in {fname}")

    def test_standalone_datasource(self):
        """Verify decompiling and compiling a standalone .tds file."""
        from tac.datasources import DatasourceCompiler, DatasourceDecompiler, DataSource
        decompiled_tds_dir = os.path.join(self.test_dir, "decompiled_tds")

        # Decompile .tds using DatasourceDecompiler
        DatasourceDecompiler.from_file(self.sample_tds).decompile(decompiled_tds_dir)
        self.assertTrue(os.path.exists(os.path.join(decompiled_tds_dir, "datasource.yaml")))

        # Compile .tds using DatasourceCompiler
        compiler = DatasourceCompiler(decompiled_tds_dir)
        xml_tds = compiler.compile()
        root = ET.fromstring(xml_tds)
        self.assertEqual(root.tag, "datasource")
        self.assertEqual(root.get("formatted-name"), "Snowflake Revenue Model")

    def test_cli_commands(self):
        """Verify CLI decompile, compile, clean, and diff subcommands."""
        cli_out_dir = os.path.join(self.test_dir, "cli_decompiled")
        cli_compiled = os.path.join(self.test_dir, "cli_compiled.twb")
        cli_cleaned = os.path.join(self.test_dir, "cli_cleaned.twb")

        # CLI decompile
        ret = cli_main(["decompile", self.sample_twb, cli_out_dir])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(os.path.join(cli_out_dir, "workbook.yaml")))

        # CLI compile
        ret = cli_main(["compile", cli_out_dir, cli_compiled])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(cli_compiled))

        # CLI clean
        ret = cli_main(["clean", self.sample_twb, "--output", cli_cleaned])
        self.assertEqual(ret, 0)
        with open(cli_cleaned) as f:
            self.assertNotIn("<thumbnails>", f.read())

        # CLI diff
        ret = cli_main(["diff", cli_out_dir, cli_out_dir])
        self.assertEqual(ret, 0)

        # CLI validate
        ret = cli_main(["validate", cli_out_dir])
        self.assertEqual(ret, 0)

    def test_archive_helper_unbundle_bundle(self):
        """Verify ArchiveHelper unbundle and bundle operations."""
        from tac.archive_helper import ArchiveHelper

        # 1. Bundle sample into a temporary .twbx
        test_archive = os.path.join(self.test_dir, "test_bundle.twbx")
        ArchiveHelper.bundle(self.sample_twb, test_archive)
        self.assertTrue(ArchiveHelper.is_packaged(test_archive))

        # 2. Unbundle the .twbx
        extract_dir = os.path.join(self.test_dir, "extracted_archive")
        res = ArchiveHelper.unbundle(test_archive, extract_dir, save_as_original=True)
        self.assertEqual(res["xml_type"], "twb")
        self.assertTrue(os.path.exists(res["xml_path"]))
        self.assertTrue(res["xml_path"].endswith("original.twb"))


    def test_yaml_flow_sequences(self):
        """Inline flow sequences parse as lists; bracketed identifiers stay strings."""
        data = load_yaml(
            'a: ["United States", "Canada"]\n'
            "b: [x, y, 3]\n"
            "c: []\n"
            "d: [Calculation_123]\n"
        )
        self.assertEqual(data["a"], ["United States", "Canada"])
        self.assertEqual(data["b"], ["x", "y", 3])
        self.assertEqual(data["c"], [])
        self.assertEqual(data["d"], "[Calculation_123]")

        # Strings containing brackets round-trip because dump_yaml quotes them.
        original = {"ref": "[Calculation_123]", "items": ["a", "b"]}
        self.assertEqual(load_yaml(dump_yaml(original)), original)


    def test_preserve_ids(self):
        """Verify that preserve_ids preserves exact XML column IDs on calculations."""
        decompiled_dir = os.path.join(self.test_dir, "decompiled_preserved")
        decompiler = TableauDecompiler.from_file(self.sample_tds, preserve_ids=True)
        res = decompiler.decompile(decompiled_dir)
        self.assertEqual(res["type"], "datasource")

        with open(os.path.join(decompiled_dir, "datasource.yaml")) as f:
            ds_data = load_yaml(f.read())

        self.assertIn("calculations", ds_data)
        # Check that calculations have an explicit 'id' preserved
        for calc_key, calc_val in ds_data["calculations"].items():
            self.assertIn("id", calc_val)
            self.assertTrue(calc_val["id"].startswith("[") and calc_val["id"].endswith("]"))


if __name__ == "__main__":
    unittest.main()

