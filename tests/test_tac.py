"""Comprehensive test suite for Tableau as Code (tac) compiler and decompiler."""

import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tac import TableauDecompiler, TableauCompiler
from tac.xml_normalizer import strip_thumbnails, normalize_windows
from tac.yaml_codec import dump_yaml, load_yaml, parse_yaml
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
                calcs = {c.get("label") or c.get("name") or k: c for k, c in ds_data["calculations"].items()}
            else:
                calcs = {c.get("label", c.get("caption", c.get("name"))): c for c in ds_data["calculations"]}
            self.assertIn("Profit Ratio", calcs)
            self.assertEqual(calcs["Profit Ratio"]["formula"], "SUM([profit]) / SUM([sales])")

        # Verify parameters
        with open(os.path.join(decompiled_dir, "datasources", "parameters.yaml")) as f:
            p_data = load_yaml(f.read())
            self.assertEqual(len(p_data["parameters"]), 1)
            p_entry = p_data["parameters"]["growth_target"] if isinstance(p_data["parameters"], dict) else p_data["parameters"][0]
            self.assertEqual(p_entry.get("label") or p_entry.get("caption"), "Growth Target")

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


    def test_multi_table_and_metadata_records(self):
        """Verify that multi-table models synthesize <object-graph> and <metadata-records>."""
        multi_table_yaml = os.path.join(self.test_dir, "multi_table.yaml")
        spec = {
            "name": "multi_table_model",
            "version": "1.0",
            "connection": {
                "type": "snowflake",
                "database": "EDW",
                "schema": "ANALYTICS",
            },
            "model": {
                "tables": {
                    "orders": {
                        "label": "Orders",
                        "physical_structure": {"type": "table", "table_name": "FACT_ORDERS"},
                    },
                    "customers": {
                        "label": "Customers",
                        "physical_structure": {"type": "table", "table_name": "DIM_CUSTOMERS"},
                    },
                },
                "relationships": [
                    {
                        "left_table": "orders",
                        "right_table": "customers",
                        "on_left": "customer_id",
                        "operator": "=",
                        "on_right": "customer_id",
                        "cardinality": "many_to_one",
                    }
                ],
            },
            "columns": {
                "order_id": {"data_type": "string", "role": "dimension", "table": "orders"},
                "sales": {"data_type": "real", "role": "measure", "table": "orders"},
                "customer_name": {"data_type": "string", "role": "dimension", "table": "customers"},
            },
        }
        with open(multi_table_yaml, "w") as f:
            f.write(dump_yaml(spec))

        compiler = TableauCompiler(multi_table_yaml)
        xml_content = compiler.compile()

        root = ET.fromstring(xml_content)
        # Verify object-graph exists
        og = root.find("object-graph")
        self.assertIsNotNone(og, "<object-graph> must be generated for multi-table models")
        objs = og.find("objects").findall("object")
        self.assertEqual(len(objs), 2)
        rels = og.find("relationships").findall("relationship")
        self.assertEqual(len(rels), 1)

        # Verify metadata-records synthesized
        mr = root.find(".//metadata-records")
        self.assertIsNotNone(mr, "<metadata-records> must be synthesized for offline column introspection")
        records = mr.findall("metadata-record")
        self.assertEqual(len(records), 3)

    def test_physical_join_compilation(self):
        """Verify that physical join structures synthesize nested <relation type='join'> elements."""
        join_yaml = os.path.join(self.test_dir, "join_table.yaml")
        spec = {
            "name": "physical_join_model",
            "version": "1.0",
            "connection": {"type": "postgres", "database": "analytics"},
            "model": {
                "tables": {
                    "combined_orders": {
                        "label": "Orders with Customers",
                        "physical_structure": {
                            "type": "join",
                            "join_type": "inner",
                            "on_left": "customer_id",
                            "operator": "=",
                            "on_right": "customer_id",
                            "left": {"type": "table", "table_name": "orders"},
                            "right": {"type": "table", "table_name": "customers"},
                        },
                    }
                }
            },
            "columns": {
                "order_id": {"data_type": "string", "role": "dimension"},
                "customer_id": {"data_type": "string", "role": "dimension"},
            },
        }
        with open(join_yaml, "w") as f:
            f.write(dump_yaml(spec))

        compiler = TableauCompiler(join_yaml)
        xml_content = compiler.compile()

        root = ET.fromstring(xml_content)
        join_rel = root.find(".//relation[@type='join']")
        self.assertIsNotNone(join_rel, "Physical join must synthesize a <relation type='join'> element")
        self.assertEqual(join_rel.get("join"), "inner")
        clause = join_rel.find("clause")
        self.assertIsNotNone(clause)
        child_rels = join_rel.findall("relation")
        self.assertEqual(len(child_rels), 2)

    def test_formula_token_resolution(self):
        """Verify that formula identifier replacement respects string literals and token boundaries."""
        from tac.compiler import resolve_formula_references
        slug_to_id = {
            "profit": "[Calculation_P]",
            "sales": "[Calculation_S]",
            "region": "[Calculation_R]",
        }
        formula = "IF [region] = '[profit]' THEN 'Sales: [sales]' ELSE 'Standard' END + [profit]"
        resolved = resolve_formula_references(formula, slug_to_id)
        # '[profit]' inside quotes must NOT be replaced
        self.assertIn("'[profit]'", resolved)
        # '[sales]' inside quotes must NOT be replaced
        self.assertIn("'Sales: [sales]'", resolved)
        # Active identifiers must be replaced
        self.assertIn("[Calculation_R]", resolved)
        self.assertIn("[Calculation_P]", resolved)

    def test_cli_logging_flags(self):
        """Verify CLI executes cleanly with --verbose and --debug flags."""
        ret = cli_main(["--verbose", "validate", self.sample_tds])
        self.assertEqual(ret, 0)
        ret = cli_main(["--debug", "validate", self.sample_tds])
        self.assertEqual(ret, 0)

    def test_formula_comments_and_lods(self):
        """Verify formula resolution and validation correctly handle comments with apostrophes and LOD curly braces."""
        from tac.compiler import resolve_formula_references
        from tac.validator import validate_calculations

        slug_to_id = {"category": "[Calculation_Cat]", "sales": "[Calculation_Sales]"}
        formula = "// Don't modify: user's custom calc\n{FIXED [category] : SUM([sales])} /* comment with 'quote' and [bracket] */"
        resolved = resolve_formula_references(formula, slug_to_id)
        # Identifiers in comment must NOT be replaced
        self.assertIn("// Don't modify: user's custom calc", resolved)
        self.assertIn("/* comment with 'quote' and [bracket] */", resolved)
        # Active identifiers must be replaced
        self.assertIn("{FIXED [Calculation_Cat] : SUM([Calculation_Sales])}", resolved)

        # Validator should recognize balanced formula despite comments
        calcs = {"lod_sales": {"formula": formula, "role": "measure", "data_type": "real"}}
        errs = validate_calculations(calcs)
        self.assertEqual(errs, [])

        # Validator should catch unclosed LOD brace
        broken_lod = "{FIXED [category] : SUM([sales])"
        errs_broken = validate_calculations({"broken": {"formula": broken_lod}})
        self.assertTrue(any("unclosed" in e for e in errs_broken))

    def test_decompiler_object_graph_and_joins(self):
        """Verify decompiler parses object-graph and physical joins into clean YAML DSL."""
        xml_source = """<?xml version='1.0' encoding='utf-8' ?>
<datasource formatted-name='MultiTable DS' inline='true' version='18.1'>
  <connection class='federated'>
    <named-connections>
      <named-connection name='hyper.0'>
        <connection class='hyper' dbname='orders.hyper' />
      </named-connection>
    </named-connections>
    <relation name='orders' table='[Orders]' type='table' />
  </connection>
  <column caption='Order ID' datatype='string' name='[order_id]' role='dimension' type='nominal' />
  <column caption='Sales' datatype='real' name='[sales]' role='measure' type='quantitative' />
  <column caption='Profit Ratio' datatype='real' name='[Calculation_PR]' role='measure' type='quantitative'>
    <calculation class='tableau' formula='[Calculation_Profit] / [sales]' />
  </column>
  <column caption='Profit' datatype='real' name='[Calculation_Profit]' role='measure' type='quantitative'>
    <calculation class='tableau' formula='[sales] * 0.2' />
  </column>
  <object-graph>
    <objects>
      <object caption='Orders' id='orders_obj'>
        <properties context=''>
          <relation join='inner' type='join'>
            <clause type='join'>
              <expression op='='>
                <expression op='[orders].[cust_id]' />
                <expression op='[customers].[cust_id]' />
              </expression>
            </clause>
            <relation name='orders' table='[Orders]' type='table' />
            <relation name='customers' table='[Customers]' type='table' />
          </relation>
        </properties>
      </object>
    </objects>
  </object-graph>
</datasource>"""
        decompiler = TableauDecompiler(xml_source)
        decomp_dir = os.path.join(self.test_dir, "test_decomp_og")
        res = decompiler.decompile(decomp_dir)
        with open(res["files"][0]) as f:
            data = load_yaml(f.read())

        self.assertIn("model", data)
        self.assertIn("tables", data["model"])
        self.assertIn("orders", data["model"]["tables"])
        ps = data["model"]["tables"]["orders"]["physical_structure"]
        self.assertEqual(ps["type"], "join")
        self.assertEqual(ps["join_type"], "inner")
        self.assertEqual(ps["on_left"], "cust_id")
        self.assertEqual(ps["on_right"], "cust_id")

        # Verify formula was rewritten using human-readable slug instead of [Calculation_Profit]
        pr_calc = data["calculations"]["profit_ratio"]
        self.assertEqual(pr_calc["formula"], "[profit] / [sales]")

    def test_cli_error_boundary(self):
        """Verify CLI error boundary catches exceptions without tracebacks."""
        ret = cli_main(["compile", "/nonexistent/path/spec.yaml", "/tmp/out.twb"])
        self.assertEqual(ret, 1)

    def test_empty_spec_validation(self):
        """Verify pre-flight validator rejects empty files."""
        from tac.validator import validate_spec_path
        empty_yaml = os.path.join(self.test_dir, "empty.yaml")
        with open(empty_yaml, "w") as f:
            f.write("")
        results = validate_spec_path(empty_yaml)
        self.assertTrue(len(results[empty_yaml]) > 0)
        self.assertIn("non-empty", results[empty_yaml][0])

    def test_bundle_datasources(self):
        """Verify ArchiveHelper.bundle_datasources bundles individual datasources into .tdsx archives."""
        from tac.archive_helper import ArchiveHelper
        spec_dir = os.path.join(self.test_dir, "multi_ds_spec")
        ds_dir = os.path.join(spec_dir, "datasources")
        os.makedirs(ds_dir, exist_ok=True)
        with open(os.path.join(ds_dir, "ds_alpha.yaml"), "w") as f:
            f.write("name: ds_alpha\ncolumns:\n  id: {data_type: int}\n")
        with open(os.path.join(ds_dir, "parameters.yaml"), "w") as f:
            f.write("parameters:\n  p1: {data_type: int, value: 1}\n")

        out_bundle_dir = os.path.join(self.test_dir, "bundled_datasources")
        archives = ArchiveHelper.bundle_datasources(spec_dir, out_bundle_dir)
        self.assertEqual(len(archives), 1)
        self.assertTrue(archives[0].endswith("ds_alpha_reconstructed.tdsx"))
        self.assertTrue(os.path.exists(archives[0]))

        # Verify parameter dependencies are compiled into the standalone .tds
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(archives[0], "r") as zf:
            tds_name = [n for n in zf.namelist() if n.endswith(".tds")][0]
            root = ET.fromstring(zf.read(tds_name).decode("utf-8"))
            dep = root.find(".//datasource-dependencies[@datasource='Parameters']")
            self.assertIsNotNone(dep, "Parameters datasource-dependencies should be emitted in standalone datasource")
            p_col = dep.find("column[@name='[p1]']")
            self.assertIsNotNone(p_col, "Parameter column [p1] should be present in dependencies")
            self.assertEqual(p_col.get("value"), "1")


    def test_aggregation_enumeration_normalization(self):
        """Verify that column aggregations are normalized to Tableau C++ enums (Avg, Sum, CountD)."""
        from tac.naming import normalize_slug_to_aggregation, normalize_aggregation_to_slug

        self.assertEqual(normalize_slug_to_aggregation("avg"), "Avg")
        self.assertEqual(normalize_slug_to_aggregation("countd"), "CountD")
        self.assertEqual(normalize_slug_to_aggregation("sum"), "Sum")
        self.assertEqual(normalize_aggregation_to_slug("Avg"), "avg")
        self.assertEqual(normalize_aggregation_to_slug("CountD"), "countd")

        # Compile datasource with aggregation: avg
        spec = {
            "name": "agg_test",
            "columns": {
                "discount": {"data_type": "real", "role": "measure", "aggregation": "avg"}
            }
        }
        spec_file = os.path.join(self.test_dir, "agg_test.yaml")
        with open(spec_file, "w") as f:
            f.write(dump_yaml(spec))

        xml_str = TableauCompiler(spec_file).compile()
        root = ET.fromstring(xml_str)
        col = root.find(".//column[@name='[discount]']")
        self.assertIsNotNone(col)
        self.assertEqual(col.get("aggregation"), "Avg", "aggregation must be TitleCase 'Avg' for Tableau C++ parser")

    def test_categorical_bin_and_set_member_resolution(self):
        """Verify that categorical-bin column references and empty-level set members resolve properly."""
        spec = {
            "name": "set_bin_test",
            "columns": {
                "product_name": {
                    "data_type": "string",
                    "role": "dimension",
                    "remote_name": "Product Name",
                },
                "category": {
                    "data_type": "string",
                    "role": "dimension",
                    "remote_name": "Category",
                },
            },
            "calculations": {
                "manufacturer": {
                    "class": "categorical-bin",
                    "column": "Product Name",
                    "id": "[Product Name (group)]",
                    "label": "Manufacturer",
                }
            },
            "sets": {
                "category_set": {
                    "field": "category",
                    "id": "[Category set]",
                    "label": "Category set",
                    "members": [],
                }
            },
        }
        spec_file = os.path.join(self.test_dir, "set_bin_test.yaml")
        with open(spec_file, "w") as f:
            f.write(dump_yaml(spec))

        xml_str = TableauCompiler(spec_file).compile()
        root = ET.fromstring(xml_str)

        # Check bin calculation
        bin_calc = root.find(".//column[@name='[Product Name (group)]']/calculation")
        self.assertIsNotNone(bin_calc)
        self.assertEqual(bin_calc.get("column"), "[Product Name]", "categorical-bin must reference compiled column ID")

        # Check set
        grp = root.find(".//group[@name='[Category set]']")
        self.assertIsNotNone(grp)
        gf = grp.find("groupfilter")
        self.assertIsNotNone(gf)
        self.assertEqual(gf.get("function"), "empty-level")
        self.assertEqual(gf.get("member"), "[Category]", "empty-level set groupfilter must have target column member")

    def test_zip_slip_prevention(self):
        """Verify that ArchiveHelper.unbundle rejects malicious archive entries attempting path traversal."""
        import zipfile
        from tac.archive_helper import ArchiveHelper

        malicious_zip = os.path.join(self.test_dir, "malicious.tdsx")
        with zipfile.ZipFile(malicious_zip, "w") as z:
            z.writestr("datasource.tds", "<datasource />")
            z.writestr("../../evil.txt", "malicious payload")

        out_dir = os.path.join(self.test_dir, "safe_extract")
        with self.assertRaises(ValueError) as ctx:
            ArchiveHelper.unbundle(malicious_zip, out_dir)
        self.assertIn("path traversal", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

