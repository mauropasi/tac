"""Comprehensive test suite for Tableau Unpacker and Packer."""

import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tableau_unpacker.unpacker import TableauUnpacker
from tableau_unpacker.packer import TableauPacker
from tableau_unpacker.xml_normalizer import strip_thumbnails, normalize_windows
from tableau_unpacker.yaml_codec import dump_yaml, load_yaml
from tableau_unpacker.cli import main as cli_main


class TestTableauUnpackerPacker(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.sample_twb = os.path.abspath("examples/sample_superstore.twb")
        self.sample_tds = os.path.abspath("examples/sample_datasource.tds")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_unpack_workbook(self):
        """Verify that unpacking a .twb decomposes it into the expected modular YAML specs."""
        unpacked_dir = os.path.join(self.test_dir, "unpacked_superstore")
        unpacker = TableauUnpacker.from_file(self.sample_twb)
        res = unpacker.unpack(unpacked_dir)

        self.assertEqual(res["type"], "workbook")
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "workbook.yaml")))
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "datasources", "superstore_analytics.yaml")))
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "datasources", "parameters.yaml")))
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "worksheets", "sales_by_region.yaml")))
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "worksheets", "profit_overview.yaml")))
        self.assertTrue(os.path.exists(os.path.join(unpacked_dir, "dashboards", "executive_summary.yaml")))

        # Verify content of calculations
        with open(os.path.join(unpacked_dir, "datasources", "superstore_analytics.yaml")) as f:
            ds_data = load_yaml(f.read())
            self.assertEqual(ds_data["caption"], "Superstore Analytics")
            calcs = {c["caption"]: c for c in ds_data["calculations"]}
            self.assertIn("Profit Ratio", calcs)
            self.assertEqual(calcs["Profit Ratio"]["formula"], "SUM([profit]) / SUM([sales])")

        # Verify parameters
        with open(os.path.join(unpacked_dir, "datasources", "parameters.yaml")) as f:
            p_data = load_yaml(f.read())
            self.assertEqual(len(p_data["parameters"]), 1)
            self.assertEqual(p_data["parameters"][0]["caption"], "Growth Target")

        # Verify worksheet shelves and marks
        with open(os.path.join(unpacked_dir, "worksheets", "sales_by_region.yaml")) as f:
            ws_data = load_yaml(f.read())
            self.assertEqual(ws_data["mark"], "bar")
            self.assertEqual(ws_data["rows"], "[federated.0superstore].[sum:sales:qk]")
            self.assertEqual(ws_data["cols"], "[federated.0superstore].[none:region:nk]")
            self.assertIn("color", ws_data["encodings"])

    def test_pack_workbook(self):
        """Verify that packing modular YAML specs reconstructs a valid, clean .twb XML."""
        unpacked_dir = os.path.join(self.test_dir, "unpacked_superstore")
        TableauUnpacker.from_file(self.sample_twb).unpack(unpacked_dir)

        packer = TableauPacker(unpacked_dir)
        xml_str = packer.pack()

        # Parse generated XML
        root = ET.fromstring(xml_str)
        self.assertEqual(root.tag, "workbook")
        self.assertIsNone(root.find("thumbnails"), "Thumbnails must be stripped in clean build")
        self.assertIsNotNone(root.find("datasources"))
        self.assertIsNotNone(root.find("worksheets"))
        self.assertIsNotNone(root.find("dashboards"))
        self.assertIsNotNone(root.find("windows"))

        # Verify worksheets exist in reconstructed XML
        sheets = root.find("worksheets").findall("worksheet")
        self.assertEqual(len(sheets), 2)
        sheet_names = {s.get("name") for s in sheets}
        self.assertIn("Sales by Region", sheet_names)
        self.assertIn("Profit Overview", sheet_names)

        # Verify dashboard exists
        dash = root.find("dashboards").find("dashboard")
        self.assertEqual(dash.get("name"), "Executive Summary")

    def test_roundtrip_idempotence(self):
        """Verify that unpack -> pack -> unpack produces 100% identical modular YAML specs."""
        unpacked_1 = os.path.join(self.test_dir, "unpacked_1")
        packed_twb = os.path.join(self.test_dir, "reconstructed.twb")
        unpacked_2 = os.path.join(self.test_dir, "unpacked_2")

        # Cycle 1: Source -> Unpack 1
        TableauUnpacker.from_file(self.sample_twb).unpack(unpacked_1)

        # Cycle 2: Unpack 1 -> Pack -> Reconstructed TWB
        reconstructed_xml = TableauPacker(unpacked_1).pack()
        with open(packed_twb, "w", encoding="utf-8") as f:
            f.write(reconstructed_xml)

        # Cycle 3: Reconstructed TWB -> Unpack 2
        TableauUnpacker.from_file(packed_twb).unpack(unpacked_2)

        # Compare directories
        for root_dir, dirs, files in os.walk(unpacked_1):
            rel_dir = os.path.relpath(root_dir, unpacked_1)
            target_dir = os.path.join(unpacked_2, rel_dir)
            for fname in files:
                f1_path = os.path.join(root_dir, fname)
                f2_path = os.path.join(target_dir, fname)
                self.assertTrue(os.path.exists(f2_path), f"Missing file in cycle 2: {fname}")
                with open(f1_path, "r") as f1, open(f2_path, "r") as f2:
                    content1 = f1.read()
                    content2 = f2.read()
                    self.assertEqual(content1, content2, f"Discrepancy found in {fname}")

    def test_standalone_datasource(self):
        """Verify unpacking and packing a standalone .tds file."""
        unpacked_tds_dir = os.path.join(self.test_dir, "unpacked_tds")
        reconstructed_tds_path = os.path.join(self.test_dir, "reconstructed.tds")

        # Unpack .tds
        TableauUnpacker.from_file(self.sample_tds).unpack(unpacked_tds_dir)
        self.assertTrue(os.path.exists(os.path.join(unpacked_tds_dir, "datasource.yaml")))

        # Pack .tds
        packer = TableauPacker(unpacked_tds_dir)
        xml_tds = packer.pack()
        root = ET.fromstring(xml_tds)
        self.assertEqual(root.tag, "datasource")
        self.assertEqual(root.get("formatted-name"), "Snowflake Revenue Model")

    def test_cli_commands(self):
        """Verify CLI unpack, pack, clean, and diff subcommands."""
        cli_out_dir = os.path.join(self.test_dir, "cli_unpacked")
        cli_packed = os.path.join(self.test_dir, "cli_packed.twb")
        cli_cleaned = os.path.join(self.test_dir, "cli_cleaned.twb")

        # CLI unpack
        ret = cli_main(["unpack", self.sample_twb, cli_out_dir])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(os.path.join(cli_out_dir, "workbook.yaml")))

        # CLI pack
        ret = cli_main(["pack", cli_out_dir, cli_packed])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(cli_packed))

        # CLI clean
        ret = cli_main(["clean", self.sample_twb, "--output", cli_cleaned])
        self.assertEqual(ret, 0)
        with open(cli_cleaned) as f:
            self.assertNotIn("<thumbnails>", f.read())

        # CLI diff
        ret = cli_main(["diff", cli_out_dir, cli_out_dir])
        self.assertEqual(ret, 0)

        # CLI deconstruct & reconstruct
        cli_spec_dir = os.path.join(self.test_dir, "cli_spec")
        cli_recon = os.path.join(self.test_dir, "cli_recon.twb")
        self.assertEqual(cli_main(["deconstruct", self.sample_twb, cli_spec_dir]), 0)
        self.assertTrue(os.path.exists(os.path.join(cli_spec_dir, "workbook.yaml")))
        self.assertEqual(cli_main(["reconstruct", cli_spec_dir, cli_recon]), 0)
        self.assertTrue(os.path.exists(cli_recon))

    def test_archive_helper_unbundle_bundle(self):
        """Verify ArchiveHelper unbundle and bundle operations."""
        from tableau_unpacker.archive_helper import ArchiveHelper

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


if __name__ == "__main__":
    unittest.main()
