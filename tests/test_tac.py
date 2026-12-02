"""Comprehensive test suite for Tableau as Code (tac) compiler, decompiler, schema, and validator."""

import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tac.compiler import DatasourceCompiler, TableauCompiler
from tac.decompiler import DatasourceDecompiler, TableauDecompiler
from tac.utils.xml_utils import strip_thumbnails, normalize_windows
from tac.dsl.codec import dump_yaml, load_yaml, parse_yaml
from tac.cli import main as cli_main


TAC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestTac(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.sample_twb = os.path.join(TAC_ROOT, "examples", "decompile", "sample_superstore.twb")
        self.sample_tds = os.path.join(TAC_ROOT, "examples", "decompile", "sample_datasource.tds")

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

        # Verify content of calculations and canonical tables structure
        with open(os.path.join(decompiled_dir, "datasources", "superstore_analytics.yaml")) as f:
            ds_data = load_yaml(f.read())
            self.assertEqual(ds_data["caption"], "Superstore Analytics")
            self.assertIn("models", ds_data)
            calcs = {c.get("label") or c.get("name") or k: c for k, c in ds_data["calculations"].items()}
            self.assertIn("Profit Ratio", calcs)
            self.assertEqual(calcs["Profit Ratio"]["formula"], "SUM([profit]) / SUM([sales])")

        # Verify parameters
        with open(os.path.join(decompiled_dir, "datasources", "parameters.yaml")) as f:
            p_data = load_yaml(f.read())
            self.assertEqual(len(p_data["parameters"]), 1)
            p_entry = p_data["parameters"]["growth_target"]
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
        decompiled_tds_dir = os.path.join(self.test_dir, "decompiled_tds")

        # Decompile .tds using DatasourceDecompiler
        DatasourceDecompiler.from_file(self.sample_tds).decompile(decompiled_tds_dir)
        self.assertTrue(os.path.exists(os.path.join(decompiled_tds_dir, "sources.yaml")))
        self.assertTrue(os.path.exists(os.path.join(decompiled_tds_dir, "semantics.yaml")))

        # Compile .tds using DatasourceCompiler
        compiler = DatasourceCompiler(decompiled_tds_dir)
        xml_tds = compiler.compile()
        root = ET.fromstring(xml_tds)
        self.assertEqual(root.tag, "datasource")
        self.assertEqual(root.get("formatted-name"), "Snowflake Revenue Model")

    def test_cli_commands(self):
        """Verify CLI validate, compile, decompile, bundle, and unbundle subcommands."""
        cli_out_dir = os.path.join(self.test_dir, "cli_decompiled")
        cli_compiled = os.path.join(self.test_dir, "cli_compiled.tds")
        cli_bundled = os.path.join(self.test_dir, "cli_bundled.tdsx")
        cli_unbundled = os.path.join(self.test_dir, "cli_unbundled")

        # Prepare dummy local asset directory
        assets_in = os.path.join(self.test_dir, "local_assets")
        os.makedirs(os.path.join(assets_in, "Data", "Extracts"), exist_ok=True)
        with open(os.path.join(assets_in, "Data", "Extracts", "sample.hyper"), "wb") as f:
            f.write(b"HYPER_STUB")

        # 1. CLI decompile (.tds -> YAML)
        ret = cli_main(["decompile", self.sample_tds, cli_out_dir])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(os.path.join(cli_out_dir, "sources.yaml")))
        self.assertTrue(os.path.exists(os.path.join(cli_out_dir, "semantics.yaml")))

        # 2. CLI validate
        ret = cli_main(["validate", cli_out_dir])
        self.assertEqual(ret, 0)

        # 3. CLI compile (YAML -> .tds)
        ret = cli_main(["compile", cli_out_dir, cli_compiled])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(cli_compiled))

        # 4. CLI bundle (.tds + assets -> .tdsx)
        ret = cli_main(["bundle", cli_compiled, cli_bundled, "--assets", assets_in])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(cli_bundled))

        # 5. CLI unbundle (.tdsx -> original.tds + assets/)
        ret = cli_main(["unbundle", cli_bundled, cli_unbundled])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(os.path.join(cli_unbundled, "original.tds")))
        self.assertTrue(os.path.exists(os.path.join(cli_unbundled, "assets", "Data", "Extracts", "sample.hyper")))

        # 6. CLI decompile directly on .tdsx with directory entries
        cli_tdsx_decomp = os.path.join(self.test_dir, "cli_tdsx_decomp")
        ret = cli_main(["decompile", cli_bundled, cli_tdsx_decomp])
        self.assertEqual(ret, 0)
        self.assertTrue(os.path.exists(os.path.join(cli_tdsx_decomp, "sources.yaml")))
        self.assertTrue(os.path.exists(os.path.join(cli_tdsx_decomp, "semantics.yaml")))
        self.assertTrue(os.path.exists(os.path.join(cli_tdsx_decomp, "assets", "Data", "Extracts", "sample.hyper")))

    def test_archive_helper_unbundle_bundle(self):
        """Verify ArchiveHelper unbundle and bundle operations."""
        from tac.bundler import ArchiveHelper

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
        """Inline flow sequences parse as lists; quoted bracketed identifiers stay strings."""
        data = load_yaml(
            'a: ["United States", "Canada"]\n'
            "b: [x, y, 3]\n"
            "c: []\n"
            'd: "[Calculation_123]"\n'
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

        with open(os.path.join(decompiled_dir, "semantics.yaml")) as f:
            ds_data = load_yaml(f.read())

        self.assertIn("calculations", ds_data)
        for calc_key, calc_val in ds_data["calculations"].items():
            self.assertIn("id", calc_val)
            self.assertTrue(calc_val["id"].startswith("[") and calc_val["id"].endswith("]"))

    def test_multi_table_and_metadata_records(self):
        """Verify that multi-table models synthesize <object-graph> and <metadata-records>."""
        multi_table_yaml = os.path.join(self.test_dir, "multi_table.yaml")
        spec = {
            "name": "multi_table_model",
            "version": "18.1",
            "connection": {
                "type": "snowflake",
                "database": "EDW",
                "schema": "ANALYTICS",
            },
            "tables": {
                "orders": {
                    "model": "orders",
                    "label": "Orders",
                },
                "customers": {
                    "model": "customers",
                    "label": "Customers",
                },
            },
            "models": {
                "orders": {
                    "type": "source_table",
                    "table_name": "FACT_ORDERS",
                },
                "customers": {
                    "type": "source_table",
                    "table_name": "DIM_CUSTOMERS",
                },
            },
            "columns": {
                "order_id": {"table": "orders", "data_type": "string"},
                "sales": {"table": "orders", "data_type": "real", "role": "measure"},
                "customer_id": {"table": "customers", "data_type": "string"},
                "customer_name": {"table": "customers", "data_type": "string"},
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
        }
        with open(multi_table_yaml, "w") as f:
            f.write(dump_yaml(spec))

        compiler = TableauCompiler(multi_table_yaml)
        xml_content = compiler.compile()

        root = ET.fromstring(xml_content)
        og = root.find("object-graph")
        self.assertIsNotNone(og, "<object-graph> must be generated for multi-table models")
        objs = og.find("objects").findall("object")
        self.assertEqual(len(objs), 2)
        rels = og.find("relationships").findall("relationship")
        self.assertEqual(len(rels), 1)

        mr = root.find(".//metadata-records")
        self.assertIsNotNone(mr, "<metadata-records> must be synthesized for offline column introspection")
        records = mr.findall("metadata-record")
        self.assertEqual(len(records), 4)

    def test_physical_join_compilation(self):
        """Verify that physical join structures synthesize nested <relation type='join'> elements."""
        join_yaml = os.path.join(self.test_dir, "join_table.yaml")
        spec = {
            "name": "physical_join_model",
            "version": "18.1",
            "connection": {"type": "postgres", "database": "analytics"},
            "tables": {
                "combined_orders": {
                    "model": "combined_orders",
                    "label": "Orders with Customers",
                }
            },
            "models": {
                "orders": {"type": "source_table", "table_name": "orders"},
                "customers": {"type": "source_table", "table_name": "customers"},
                "combined_orders": {
                    "type": "inner_join",
                    "left": "orders",
                    "right": "customers",
                    "using": "customer_id",
                },
            },
            "columns": {
                "order_id": {"data_type": "string"},
                "customer_id": {"data_type": "string"},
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
        self.assertIn("'[profit]'", resolved)
        self.assertIn("'Sales: [sales]'", resolved)
        self.assertIn("[Calculation_R]", resolved)
        self.assertIn("[Calculation_P]", resolved)

    def test_cli_logging_flags(self):
        """Verify CLI executes cleanly with --verbose and --debug flags on both .tds and .twb."""
        ret = cli_main(["--verbose", "validate", self.sample_tds])
        self.assertEqual(ret, 0)
        ret = cli_main(["--debug", "validate", self.sample_tds])
        self.assertEqual(ret, 0)
        ret = cli_main(["validate", self.sample_twb])
        self.assertEqual(ret, 0)

    def test_formula_comments_and_lods(self):
        """Verify formula resolution and validation correctly handle comments with apostrophes and LOD curly braces."""
        from tac.compiler import resolve_formula_references
        from tac.dsl.validator import validate_calculations

        slug_to_id = {"category": "[Calculation_Cat]", "sales": "[Calculation_Sales]"}
        formula = "// Don't modify: user's custom calc\n{FIXED [category] : SUM([sales])} /* comment with 'quote' and [bracket] */"
        resolved = resolve_formula_references(formula, slug_to_id)
        self.assertIn("// Don't modify: user's custom calc", resolved)
        self.assertIn("/* comment with 'quote' and [bracket] */", resolved)
        self.assertIn("{FIXED [Calculation_Cat] : SUM([Calculation_Sales])}", resolved)

        calcs = {"lod_sales": {"formula": formula, "role": "measure", "data_type": "real"}}
        errs = validate_calculations(calcs)
        self.assertEqual(errs, [])

        broken_lod = "{FIXED [category] : SUM([sales])"
        errs_broken = validate_calculations({"broken": {"formula": broken_lod}})
        self.assertTrue(any("unclosed" in e for e in errs_broken))

    def test_decompiler_object_graph_and_joins(self):
        """Verify decompiler parses object-graph and physical joins into canonical YAML DSL."""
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

        self.assertIn("models", data)
        self.assertIn("orders", data["models"])
        join_info = data["models"]["orders"]
        self.assertEqual(join_info["type"], "inner_join")
        self.assertEqual(join_info["using"], "cust_id")

        with open(res["files"][1]) as f:
            sem_data = load_yaml(f.read())
        pr_calc = sem_data["calculations"]["profit_ratio"]
        self.assertEqual(pr_calc["formula"], "[profit] / [sales]")

    def test_cli_error_boundary(self):
        """Verify CLI error boundary catches exceptions without tracebacks."""
        ret = cli_main(["compile", "/nonexistent/path/spec.yaml", "/tmp/out.twb"])
        self.assertEqual(ret, 1)

    def test_empty_spec_validation(self):
        """Verify pre-flight validator rejects empty files."""
        from tac.dsl.validator import validate_spec_path
        empty_yaml = os.path.join(self.test_dir, "empty.yaml")
        with open(empty_yaml, "w") as f:
            f.write("")
        results = validate_spec_path(empty_yaml)
        self.assertTrue(len(results[empty_yaml]) > 0)
        self.assertIn("non-empty", results[empty_yaml][0])

    def test_standalone_datasource_parameters(self):
        """Verify DatasourceCompiler emits Parameters datasource-dependencies for standalone datasources."""
        spec_path = os.path.join(self.test_dir, "ds_with_params.yaml")
        with open(spec_path, "w") as f:
            f.write(
                "name: ds_alpha\n"
                "connection:\n"
                "  type: hyper\n"
                "tables:\n"
                "  main:\n"
                "    model: main\n"
                "models:\n"
                "  main:\n"
                "    type: source_table\n"
                "    table_name: main\n"
                "columns:\n"
                "  id: {data_type: integer, role: dimension}\n"
                "parameters:\n"
                "  p1: {data_type: integer, default: 1}\n"
            )

        xml_str = DatasourceCompiler(spec_path).compile()
        root = ET.fromstring(xml_str)
        dep = root.find(".//datasource-dependencies[@datasource='Parameters']")
        self.assertIsNotNone(dep, "Parameters datasource-dependencies should be emitted in standalone datasource")
        p_col = dep.find("column[@name='[p1]']")
        self.assertIsNotNone(p_col, "Parameter column [p1] should be present in dependencies")
        self.assertEqual(p_col.get("value"), "1")

    def test_aggregation_enumeration_normalization(self):
        """Verify that column aggregations are normalized to Tableau C++ enums (Avg, Sum, CountD)."""
        from tac.utils.naming import normalize_slug_to_aggregation, normalize_aggregation_to_slug

        self.assertEqual(normalize_slug_to_aggregation("avg"), "Avg")
        self.assertEqual(normalize_slug_to_aggregation("countd"), "CountD")
        self.assertEqual(normalize_slug_to_aggregation("sum"), "Sum")
        self.assertEqual(normalize_aggregation_to_slug("Avg"), "avg")
        self.assertEqual(normalize_aggregation_to_slug("CountD"), "countd")

        spec = {
            "name": "agg_test",
            "connection": {"type": "hyper"},
            "tables": {
                "orders": {
                    "model": "orders",
                }
            },
            "models": {
                "orders": {
                    "type": "source_table",
                    "table_name": "orders",
                }
            },
            "columns": {
                "discount": {"data_type": "real", "role": "measure", "aggregation": "avg"}
            },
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
            "connection": {"type": "hyper"},
            "tables": {
                "products": {
                    "model": "products",
                }
            },
            "models": {
                "products": {
                    "type": "source_table",
                    "table_name": "products",
                }
            },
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

        bin_calc = root.find(".//column[@name='[Product Name (group)]']/calculation")
        self.assertIsNotNone(bin_calc)
        self.assertEqual(bin_calc.get("column"), "[Product Name]", "categorical-bin must reference compiled column ID")

        grp = root.find(".//group[@name='[Category set]']")
        self.assertIsNotNone(grp)
        gf = grp.find("groupfilter")
        self.assertIsNotNone(gf)
        self.assertEqual(gf.get("function"), "empty-level")
        self.assertEqual(gf.get("member"), "[Category]", "empty-level set groupfilter must have target column member")

    def test_zip_slip_prevention(self):
        """Verify that ArchiveHelper.unbundle rejects malicious archive entries attempting path traversal."""
        import zipfile
        from tac.bundler import ArchiveHelper

        malicious_zip = os.path.join(self.test_dir, "malicious.tdsx")
        with zipfile.ZipFile(malicious_zip, "w") as z:
            z.writestr("datasource.tds", "<datasource />")
            z.writestr("../../evil.txt", "malicious payload")

        out_dir = os.path.join(self.test_dir, "safe_extract")
        with self.assertRaises(ValueError) as ctx:
            ArchiveHelper.unbundle(malicious_zip, out_dir)
        self.assertIn("path traversal", str(ctx.exception))

    def test_canonical_schema_and_semantic_validator(self):
        """Verify strict schema validation and all Tier 2 semantic rules."""
        from tac.dsl.schema import DataSource
        from tac.dsl.validator import validate_datasource

        with open(os.path.join(TAC_ROOT, "examples", "compile", "sample_datasource.yaml"), "r", encoding="utf-8") as f:
            valid_spec = load_yaml(f.read())

        self.assertEqual(validate_datasource(valid_spec), [])
        model = DataSource.model_validate(valid_spec)
        self.assertEqual(model.name, "retail_sales_analytics")
        self.assertEqual(model.caption, "Snowflake Revenue Model")
        self.assertEqual(model.columns["order_id"].role, "dimension")
        self.assertEqual(model.columns["order_id"].table, "orders")
        self.assertEqual(model.columns["sales"].type, "quantitative")
        self.assertEqual(model.hierarchies["geography"].levels, ["country", "state", "city"])
        self.assertEqual(model.parameters["target_profit_margin"].range.granularity, 0.01)

        # 1. Undeclared formula reference in calculation (SEM-REF-003)
        bad_calc = load_yaml(dump_yaml(valid_spec))
        bad_calc["calculations"]["profit_ratio"]["formula"] = "SUM([nonexistent_col]) / SUM([sales])"
        errs = validate_datasource(bad_calc)
        self.assertTrue(any("SEM-REF-003" in e and "nonexistent_col" in e for e in errs))

        # 2. Undeclared column in relationship (SEM-REL-002)
        bad_rel = load_yaml(dump_yaml(valid_spec))
        bad_rel["relationships"][0]["on_left"] = "missing_fk"
        errs = validate_datasource(bad_rel)
        self.assertTrue(any("SEM-REL-002" in e and "missing_fk" in e for e in errs))

        # 3. Undeclared extract increment_key (SEM-EXT-001)
        bad_ext = load_yaml(dump_yaml(valid_spec))
        bad_ext["extract"]["refresh"]["increment_key"] = "missing_date"
        errs = validate_datasource(bad_ext)
        self.assertTrue(any("SEM-EXT-001" in e and "missing_date" in e for e in errs))

        # 4. Unlisted folder when top-level folders is specified (SEM-FLD-001)
        bad_folder = load_yaml(dump_yaml(valid_spec))
        bad_folder["columns"]["order_id"]["folder"] = "Unlisted Folder"
        errs = validate_datasource(bad_folder)
        self.assertTrue(any("SEM-FLD-001" in e and "Unlisted Folder" in e for e in errs))

        # 5. Unknown key rejected by strict schema (extra="forbid")
        bad_extra = load_yaml(dump_yaml(valid_spec))
        bad_extra["unknown_top_key"] = True
        errs = validate_datasource(bad_extra)
        self.assertTrue(any("Schema validation error" in e for e in errs))

        # 6. Multi-table column missing 'table' attribute fails validation
        bad_missing_tbl = load_yaml(dump_yaml(valid_spec))
        bad_missing_tbl["columns"]["order_id"].pop("table")
        errs = validate_datasource(bad_missing_tbl)
        self.assertTrue(
            any("must specify 'table' when datasource defines multiple tables" in e for e in errs),
            f"Got errors: {errs}",
        )

        # 7. Column referencing unknown table fails validation
        bad_unknown_tbl = load_yaml(dump_yaml(valid_spec))
        bad_unknown_tbl["columns"]["order_id"]["table"] = "nonexistent_table"
        errs = validate_datasource(bad_unknown_tbl)
        self.assertTrue(any("references unknown table 'nonexistent_table'" in e for e in errs), f"Got errors: {errs}")

        # 8. Duplicate slug across columns and calculations fails SEM-ID-001
        bad_dup_slug = load_yaml(dump_yaml(valid_spec))
        bad_dup_slug["calculations"]["order_id"] = {
            "formula": "[sales] * 2",
            "data_type": "real",
            "role": "measure",
        }
        errs = validate_datasource(bad_dup_slug)
        self.assertTrue(any("SEM-ID-001" in e and "order_id" in e for e in errs), f"Got errors: {errs}")

        # 9. Duplicate field within the same hierarchy fails SEM-HIE-001
        bad_dup_in_h = load_yaml(dump_yaml(valid_spec))
        bad_dup_in_h["hierarchies"]["geography"]["levels"] = ["country", "state", "country"]
        errs = validate_datasource(bad_dup_in_h)
        self.assertTrue(any("SEM-HIE-001" in e and "country" in e for e in errs), f"Got errors: {errs}")

        # 10. Field appearing across multiple hierarchies fails SEM-HIE-001 (even via label/alias)
        bad_cross_h = load_yaml(dump_yaml(valid_spec))
        bad_cross_h["columns"]["country"]["label"] = "Country Name"
        bad_cross_h["hierarchies"]["sales_geo"] = {
            "label": "Sales Geography",
            "levels": ["Country Name", "customer_id"],
        }
        errs = validate_datasource(bad_cross_h)
        self.assertTrue(
            any("SEM-HIE-001" in e and "geography" in e and "sales_geo" in e for e in errs),
            f"Got errors: {errs}",
        )

        # 11. Hierarchy may include a declared group (validated after sets/groups registration)
        valid_group_h = load_yaml(dump_yaml(valid_spec))
        valid_group_h["hierarchies"]["geography"]["levels"] = ["sales_territory", "country", "state", "city"]
        self.assertEqual(validate_datasource(valid_group_h), [])

    def test_workbook_window_normalization(self):
        """Verify workbook decompiler normalizes transient window attributes and XSD child sequence."""
        from tac.decompiler import WorkbookDecompiler

        raw_twb = """<?xml version='1.0' encoding='utf-8' ?>
<workbook version='18.1'>
  <datasources />
  <worksheets>
    <worksheet name='Sheet 1'>
      <table><view /><style /><panes /><rows /><cols /></table>
    </worksheet>
  </worksheets>
  <windows>
    <window class='worksheet' name='Sheet 1' x='120' y='45'>
      <active id='1' />
      <selection-transient />
    </window>
    <window class='source-data' name='Data Source' />
  </windows>
</workbook>"""
        wb_ir = WorkbookDecompiler(raw_twb).to_ir()
        self.assertEqual(len(wb_ir.windows), 1)
        win = wb_ir.windows[0]
        self.assertNotIn("x", win["attrib"])
        self.assertNotIn("y", win["attrib"])
        child_tags = [c["tag"] for c in win.get("children", [])]
        self.assertEqual(child_tags, ["cards", "active"])

    def test_calculation_geographic_role_and_aliases_roundtrip(self):
        """Verify Calculation inherits BaseField and round-trips geographic_role and aliases."""
        import xml.etree.ElementTree as ET
        from tac.compiler.datasource import dsl_to_ir, emit_datasource_ir
        from tac.decompiler.datasource import xml_to_ir, ir_to_dsl

        spec = {
            "name": "calc_parity",
            "connection": {"type": "postgres", "server": "localhost", "database": "db"},
            "models": {"orders": {"type": "source_table", "table_name": "FACT_ORDERS"}},
            "tables": {"orders": {"model": "orders"}},
            "columns": {
                "raw_country": {"data_type": "string", "role": "dimension"}
            },
            "calculations": {
                "clean_country": {
                    "label": "Clean Country",
                    "formula": "UPPER([raw_country])",
                    "data_type": "string",
                    "role": "dimension",
                    "geographic_role": "country",
                    "aliases": {"US": "United States", "UK": "United Kingdom"},
                }
            },
        }
        ds_ir = dsl_to_ir(spec)
        ds_elem = emit_datasource_ir(ds_ir)
        xml_str = ET.tostring(ds_elem, encoding="unicode")
        self.assertIn('semantic-role="[Country].[Name]"', xml_str)
        self.assertIn('<alias key="&quot;US&quot;" value="United States"', xml_str)
        self.assertLess(xml_str.index("<calculation"), xml_str.index("<aliases>"))

        ir_back = xml_to_ir(ds_elem)
        dsl_out = ir_to_dsl(ir_back)
        calc = dsl_out["calculations"]["clean_country"]
        self.assertEqual(calc["geographic_role"], "country")
        self.assertEqual(calc["aliases"], {"US": "United States", "UK": "United Kingdom"})

    def test_multi_connection_roundtrip_and_validation(self):
        """Verify multi-connection datasources compile, decompile, and validate Model.connection."""
        import xml.etree.ElementTree as ET
        from tac.compiler.datasource import dsl_to_ir, emit_datasource_ir
        from tac.decompiler.datasource import xml_to_ir, ir_to_dsl
        from tac.dsl.validator import validate_datasource

        spec = {
            "name": "multi_conn_ds",
            "connections": {
                "warehouse": {
                    "type": "postgres",
                    "server": "db.internal",
                    "database": "analytics",
                },
                "targets_csv": {
                    "type": "csv",
                    "filename": "targets.csv",
                },
            },
            "models": {
                "orders": {
                    "type": "source_table",
                    "connection": "warehouse",
                    "table_name": "FACT_ORDERS",
                },
                "targets": {
                    "type": "source_table",
                    "connection": "targets_csv",
                    "table_name": "TARGETS",
                },
                "orders_with_targets": {
                    "type": "left_join",
                    "left": "orders",
                    "right": "targets",
                    "using": "region",
                },
            },
            "tables": {
                "orders_with_targets": {"model": "orders_with_targets"}
            },
            "columns": {
                "region": {"data_type": "string", "role": "dimension"},
                "sales": {"data_type": "real", "role": "measure"},
            },
        }
        self.assertEqual(validate_datasource(spec), [])

        ds_ir = dsl_to_ir(spec)
        ds_elem = emit_datasource_ir(ds_ir)
        xml_str = ET.tostring(ds_elem, encoding="unicode")
        self.assertIn('name="postgres.warehouse"', xml_str)
        self.assertIn('name="textscan.targets_csv"', xml_str)
        self.assertIn('connection="postgres.warehouse"', xml_str)
        self.assertIn('connection="textscan.targets_csv"', xml_str)

        dsl_out = ir_to_dsl(xml_to_ir(ds_elem))
        self.assertIn("warehouse", dsl_out["connections"])
        self.assertIn("targets_csv", dsl_out["connections"])
        self.assertEqual(dsl_out["models"]["fact_orders"]["connection"], "warehouse")
        self.assertEqual(dsl_out["models"]["targets"]["connection"], "targets_csv")
        self.assertEqual(validate_datasource(dsl_out), [])

        # Omitting connection when len(connections) > 1 must fail validation
        bad_spec = dict(spec)
        bad_spec["models"] = dict(spec["models"])
        bad_spec["models"]["orders"] = {"type": "source_table", "table_name": "FACT_ORDERS"}
        errs = validate_datasource(bad_spec)
        self.assertTrue(any("must specify 'connection'" in e for e in errs))

    def test_documentation_yaml_examples_validate(self):
        """Verify documented YAML examples pass validation, schema __all__ is intact, and column checks run."""
        import re
        from tac.dsl import schema
        from tac.dsl.schema import DataSource, DataSourceSources, DataSourceSemantics
        from tac.dsl.validator import validate_datasource

        # Verify DataSourceSources and DataSourceSemantics cleanly partition DataSource
        src_fields = set(DataSourceSources.field_names())
        sem_fields = set(DataSourceSemantics.field_names())
        all_fields = set(DataSource.field_names())
        self.assertEqual(src_fields & sem_fields, set())
        self.assertEqual(src_fields | sem_fields, all_fields)

        doc_targets = [
            (os.path.join(TAC_ROOT, "README.md"), None),
            (os.path.join(TAC_ROOT, "docs", "datasources.md"), "## 2. Complete Canonical Example"),
            (os.path.join(TAC_ROOT, "docs", "architecture.md"), "### 3.1 Standalone or Embedded Data Source"),
        ]
        for doc_path, section_marker in doc_targets:
            with open(doc_path, "r", encoding="utf-8") as f:
                content = f.read()
            if section_marker:
                self.assertIn(section_marker, content)
                content = content.split(section_marker, 1)[1]
            match = re.search(r"```yaml\r?\n(.*?)\r?\n```", content, re.DOTALL)
            self.assertIsNotNone(match, f"Missing YAML code block in {doc_path}")
            spec = load_yaml(match.group(1))
            self.assertIsInstance(spec, dict, f"Parsed YAML must be a dict in {doc_path}")
            self.assertEqual(validate_datasource(spec), [], f"Validation failed for {doc_path}")
            model = DataSource.model_validate(spec)
            self.assertTrue(model.name)

        # Verify every symbol listed in tac.dsl.schema.__all__ resolves cleanly
        for sym in schema.__all__:
            self.assertTrue(hasattr(schema, sym), f"tac.dsl.schema missing exported symbol '{sym}'")
        star_ns = {}
        exec("from tac.dsl.schema import *", star_ns)
        for sym in schema.__all__:
            self.assertIn(sym, star_ns)

        # Verify semantic validator checks column data_type and role even without Pydantic schema pass
        bad_col_spec = {
            "name": "bad_col_types",
            "connection": {"type": "postgres", "database": "analytics"},
            "models": {"orders": {"type": "source_table", "table_name": "orders"}},
            "tables": {"orders": {"model": "orders"}},
            "columns": {
                "col_bad_dt": {"data_type": "varchar", "role": "dimension"},
                "col_bad_role": {"data_type": "integer", "role": "metric"},
            },
        }
        errs = validate_datasource(bad_col_spec, run_schema_model=False)
        self.assertTrue(any("invalid data_type 'varchar'" in e for e in errs), f"Got errors: {errs}")
        self.assertTrue(any("invalid role 'metric'" in e for e in errs), f"Got errors: {errs}")

    def test_yaml_passthrough_quoting_and_set_reference_roundtrip(self):
        """Verify YAML-1.1 keywords/numbers/leading-indent formulas and set IDs round-trip cleanly."""
        import xml.etree.ElementTree as ET
        from tac.dsl.codec import dump_yaml, load_yaml
        from tac.compiler.datasource import DatasourceCompiler
        from tac.decompiler.datasource import DatasourceDecompiler

        # 1. Emitter quotes single-line formulas and YAML-1.1 keywords/numbers/keys
        cases = {
            "TRUE": "TRUE",
            "false": "FALSE",
            "1e3": "1e3",
            "0x1F": "0x1F",
            "lead": "   IF [a] THEN 1\nEND",
            "dash": "- x",
            "tab": "a\tb",
        }
        for k, v in cases.items():
            dumped = dump_yaml({"calculations": {k: {"formula": v}}})
            loaded = load_yaml(dumped)
            self.assertEqual(loaded["calculations"][k]["formula"], v)

        # 2. Hand-authored unquoted passthrough strings stay strings, while control flags stay typed
        raw_yaml = (
            "calculations:\n"
            "  false:\n"
            "    formula: TRUE\n"
            "    hidden: true\n"
            "  sci:\n"
            "    formula: 1e3\n"
        )
        parsed = load_yaml(raw_yaml)
        self.assertEqual(parsed["calculations"]["false"]["formula"], "TRUE")
        self.assertIs(parsed["calculations"]["false"]["hidden"], True)
        self.assertEqual(parsed["calculations"]["sci"]["formula"], "1e3")

        # 3. Set reference in calculation resolves back to explicit XML set ID on compile
        spec = {
            "name": "set_ref_ds",
            "connection": {"type": "postgres", "database": "analytics"},
            "models": {"orders": {"type": "source_table", "table_name": "orders"}},
            "tables": {"orders": {"model": "orders"}},
            "columns": {
                "customer_name": {"data_type": "string", "role": "dimension"},
            },
            "sets": {
                "customer_name_set": {
                    "id": "[Customer Name Set]",
                    "field": "customer_name",
                    "label": "Customer Name Set",
                    "members": ["Alice"],
                }
            },
            "calculations": {
                "in_set_label": {
                    "formula": "IF [customer_name_set] THEN 'Yes' ELSE 'No' END",
                    "data_type": "string",
                    "role": "dimension",
                }
            },
        }
        xml_str = DatasourceCompiler.from_dict(spec)
        root = ET.fromstring(xml_str)
        calc_elem = root.find("column[@name='[Calculation_in_set_label]']/calculation")
        self.assertIsNotNone(calc_elem)
        self.assertEqual(calc_elem.get("formula"), "IF [Customer Name Set] THEN 'Yes' ELSE 'No' END")

        # And decompile -> compile keeps the set reference intact
        dsl_back = DatasourceDecompiler(xml_str).to_dict()
        self.assertEqual(
            dsl_back["calculations"]["in_set_label"]["formula"],
            "IF [customer_name_set] THEN 'Yes' ELSE 'No' END",
        )

    def test_validator_circular_calculations_and_connection_error_message(self):
        """Verify circular calculation references and updated connector error message are caught."""
        from tac.dsl.validator import validate_datasource

        spec = {
            "name": "cyc_test",
            "connection": {"type": "postgres", "database": "analytics"},
            "models": {"orders": {"type": "source_table", "table_name": "orders"}},
            "tables": {"orders": {"model": "orders"}},
            "columns": {"sales": {"data_type": "real", "role": "measure"}},
            "calculations": {
                "a": {"formula": "[b] + 1", "data_type": "real", "role": "measure"},
                "b": {"formula": "[a] + 1", "data_type": "real", "role": "measure"},
                "self_ref": {"formula": "[self_ref] + 1", "data_type": "real", "role": "measure"},
            },
        }
        errs = validate_datasource(spec, run_schema_model=False)
        self.assertTrue(any("SEM-CYC-001" in e and "a -> b -> a" in e for e in errs), f"Got: {errs}")
        self.assertTrue(any("SEM-CYC-001" in e and "self_ref -> self_ref" in e for e in errs), f"Got: {errs}")

        bad_conn = {
            "name": "bad_conn",
            "connection": {"type": "invalid_db", "database": "analytics"},
            "models": {"orders": {"type": "source_table", "table_name": "orders"}},
            "tables": {"orders": {"model": "orders"}},
            "columns": {"sales": {"data_type": "real", "role": "measure"}},
        }
        conn_errs = validate_datasource(bad_conn, run_schema_model=False)
        self.assertTrue(any("mysql" in e and "google_drive" in e for e in conn_errs), f"Got: {conn_errs}")


if __name__ == "__main__":
    unittest.main()
