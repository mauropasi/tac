"""Tests for the Tableau Intermediate Representation (IR) pipeline (`YAML <-> IR <-> XML`)."""

import os
import unittest
import xml.etree.ElementTree as ET

from tac.compiler import DatasourceCompiler
from tac.decompiler import DatasourceDecompiler
from tac.compiler.datasource import dsl_to_ir
from tac.decompiler.datasource import xml_to_ir, ir_to_dsl
from tac.ir import TableauDataSourceIR
from tac.dsl.codec import load_yaml


TAC_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestTableauIRPipeline(unittest.TestCase):

    def test_single_table_extract_invariants_and_oauth_stripping(self):
        """Single-table extract normalizes to [Extract].[Extract] and strips stray flatfile OAuth."""
        spec = {
            "name": "kpis",
            "caption": "KPIs",
            "connection": {
                "type": "excel-direct",
                "authentication": "oauth",  # Stray oauth must be stripped by IR rules
            },
            "extract": {
                "enabled": True,
                "database": "Data/Extracts/QualityMetricsDataHW _local copy.hyper",
            },
            "tables": {
                "extract": {"model": "extract"}
            },
            "models": {
                "extract": {
                    "type": "source_table",
                    "table_name": "Extract",
                }
            },
            "columns": {
                "actual": {"data_type": "real", "role": "measure", "remote_name": "Actual"},
                "measure_name": {"data_type": "string", "role": "dimension", "remote_name": "Measure Name"},
            },
        }
        ir = dsl_to_ir(spec)
        self.assertIsInstance(ir, TableauDataSourceIR)
        self.assertIsNone(ir.live_connection.authentication)
        self.assertEqual(ir.live_relation.connection, "hyper.extract")
        self.assertEqual(ir.live_relation.table, "[Extract].[Extract]")
        self.assertEqual(ir.extract.relation.table, "[Extract].[Extract]")

        # Verify compiled XML honors all IR invariants
        xml_str = DatasourceCompiler.from_dict(spec)
        root = ET.fromstring(xml_str)
        self.assertIsNone(root.find("connection").get("authentication"))
        for nc_conn in root.findall("connection/named-connections/named-connection/connection"):
            self.assertNotEqual(nc_conn.get("authentication"), "oauth")
        ext_rel = root.find("extract/connection/relation")
        self.assertIsNotNone(ext_rel)
        self.assertEqual(ext_rel.get("table"), "[Extract].[Extract]")
        for mr_parent in root.findall("extract/connection/metadata-records/metadata-record/parent-name"):
            self.assertEqual(mr_parent.text, "[Extract]")

    def test_multi_table_relationships_and_column_disambiguation(self):
        """Multi-table models disambiguate colliding remote_name IDs across XML columns, cols, metadata, and noodles."""
        spec = {
            "name": "dogs_relationships",
            "caption": "Dogs Model",
            "connection": {"type": "hyper"},
            "tables": {
                "fact_dogs": {
                    "model": "fact_dogs",
                    "id": "fact_dogs_tiny_123",
                },
                "dim_location": {
                    "model": "dim_location",
                    "id": "dim_dog_location_456",
                },
            },
            "models": {
                "fact_dogs": {
                    "type": "source_table",
                    "table_name": "fact_dogs_tiny",
                },
                "dim_location": {
                    "type": "source_table",
                    "table_name": "dim_dog_location",
                },
            },
            "columns": {
                "dog_id": {"table": "fact_dogs", "data_type": "integer", "role": "dimension", "remote_name": "ID"},
                "breed_id": {"table": "fact_dogs", "data_type": "integer", "role": "dimension"},
                "location_id": {"table": "dim_location", "data_type": "integer", "role": "dimension", "remote_name": "ID"},
                "city": {"table": "dim_location", "data_type": "string", "role": "dimension"},
            },
            "relationships": [
                {
                    "left_table": "fact_dogs",
                    "right_table": "dim_location",
                    "on_left": "dog_id",
                    "on_right": "location_id",
                    "cardinality": "many_to_one",
                }
            ],
        }
        ir = dsl_to_ir(spec)
        field_ids = [f.id for f in ir.fields]
        self.assertIn("[ID]", field_ids)
        self.assertIn("[ID (dim_dog_location_456)]", field_ids)

        xml_str = DatasourceCompiler.from_dict(spec)
        root = ET.fromstring(xml_str)
        xml_col_names = [c.get("name") for c in root.findall("column")]
        self.assertEqual(len(xml_col_names), len(set(xml_col_names)), "Compiled <column name> IDs must be unique")
        self.assertIn("[ID]", xml_col_names)
        self.assertIn("[ID (dim_dog_location_456)]", xml_col_names)

        # Relationship endpoints reference the disambiguated column IDs
        rel_exprs = [e.get("op") for e in root.findall("object-graph/relationships/relationship/expression/expression")]
        self.assertEqual(rel_exprs, ["[ID]", "[ID (dim_dog_location_456)]"])

        # Decompiling back emits flat columns with explicit `table` attribute on multi-table datasources
        dsl_back = ir_to_dsl(xml_to_ir(root))
        self.assertIn("id", dsl_back["columns"])
        self.assertEqual(dsl_back["columns"]["id"]["table"], "fact_dogs")
        self.assertEqual(dsl_back["columns"]["id_dim_dog_location_456"]["table"], "dim_location")

    def test_bidirectional_ir_pipeline_roundtrip(self):
        """YAML -> dsl_to_ir -> XML -> xml_to_ir -> ir_to_dsl -> XML is deterministic and lossless."""
        for fname in ("sample_datasource.yaml", "superstore.yaml"):
            path = os.path.join(TAC_ROOT, "examples", "compile", fname)
            with open(path, "r", encoding="utf-8") as f:
                spec_1 = load_yaml(f.read())

            xml_1 = DatasourceCompiler.from_dict(spec_1)
            parsed_ir = xml_to_ir(ET.fromstring(xml_1))
            spec_2 = ir_to_dsl(parsed_ir)
            xml_2 = DatasourceCompiler.from_dict(spec_2)

            self.assertEqual(xml_1, xml_2, f"IR pipeline round-trip XML mismatch for {fname}")

    def test_yaml_passthrough_isolation(self):
        """Undeclared YAML keys are rejected and can never pass straight through into XML."""
        spec = {
            "name": "isolated_ds",
            "tables": {
                "orders": {"model": "orders"}
            },
            "models": {
                "orders": {
                    "type": "source_table",
                    "table_name": "orders",
                }
            },
            "columns": {
                "id": {"data_type": "integer"}
            },
            "semantic_values": {"attrib": {"leaked": "true"}},
        }
        with self.assertRaises(ValueError):
            DatasourceCompiler.from_dict(spec)

    def test_datasource_compiler_and_decompiler_symmetry(self):
        """DatasourceCompiler and DatasourceDecompiler support symmetric file and in-memory APIs."""
        sample_tds = os.path.join(TAC_ROOT, "examples", "decompile", "sample_datasource.tds")
        sample_twb = os.path.join(TAC_ROOT, "examples", "decompile", "sample_superstore.twb")

        decompiler = DatasourceDecompiler.from_file(sample_tds)
        self.assertIsInstance(decompiler, DatasourceDecompiler)
        self.assertIsInstance(decompiler.to_ir(), TableauDataSourceIR)
        self.assertIsInstance(
            DatasourceCompiler(os.path.join(TAC_ROOT, "examples", "compile", "sample_datasource.yaml")).to_ir(),
            TableauDataSourceIR,
        )

        spec = decompiler.to_dict()
        recompiled_xml = DatasourceCompiler.from_dict(spec)
        self.assertEqual(DatasourceDecompiler(recompiled_xml).to_dict(), spec)

        # DatasourceDecompiler strictly rejects <workbook> XML
        with self.assertRaises(ValueError):
            DatasourceDecompiler.from_file(sample_twb)

    def test_schema_to_ir_unification_and_strict_rejection(self):
        """dsl_to_ir consumes DataSource models directly and rejects legacy list/XML-leak keys."""
        from tac.dsl.schema import DataSource
        from tac.dsl.validator import validate_datasource

        sample_yaml = os.path.join(TAC_ROOT, "examples", "compile", "sample_datasource.yaml")
        with open(sample_yaml, "r", encoding="utf-8") as f:
            spec = load_yaml(f.read())

        ds_model = DataSource.model_validate(spec)
        self.assertEqual(dsl_to_ir(ds_model), dsl_to_ir(spec))

        # Passing a list for top-level columns or calculations is strictly rejected (no legacy AST bypass)
        errs_list_cols = validate_datasource({"name": "bad", "columns": [{"name": "[id]", "datatype": "integer"}]})
        self.assertTrue(any("columns" in e for e in errs_list_cols))

        # Raw XML attribute leaks (e.g. dbname, cloudFileId) and unimplemented fields (colors) are rejected
        bad_leak = {
            "name": "bad_leak",
            "connection": {"type": "postgres", "dbname": "analytics"},
            "tables": {"orders": {"model": "orders"}},
            "models": {"orders": {"type": "source_table", "table_name": "orders"}},
            "columns": {"id": {"data_type": "integer"}},
        }
        self.assertTrue(any("Schema validation error" in e for e in validate_datasource(bad_leak)))

        bad_noop = {
            "name": "bad_noop",
            "connection": {"type": "hyper"},
            "tables": {"orders": {"model": "orders"}},
            "models": {
                "orders": {
                    "type": "source_table",
                    "table_name": "orders",
                }
            },
            "columns": {
                "id": {"data_type": "integer", "colors": {"palette": "tableau10"}}
            },
        }
        self.assertTrue(any("Schema validation error" in e for e in validate_datasource(bad_noop)))

    def test_workbook_compiler_and_decompiler_symmetry(self):
        """WorkbookCompiler and WorkbookDecompiler support symmetric IR pipeline stages."""
        import tempfile
        import xml.etree.ElementTree as ET
        from tac.compiler import WorkbookCompiler
        from tac.decompiler import WorkbookDecompiler
        from tac.ir import TableauWorkbookIR

        sample_twb = os.path.join(TAC_ROOT, "examples", "decompile", "sample_superstore.twb")
        sample_tds = os.path.join(TAC_ROOT, "examples", "decompile", "sample_datasource.tds")

        # 1. WorkbookDecompiler strictly rejects <datasource> XML
        with self.assertRaises(ValueError):
            WorkbookDecompiler.from_file(sample_tds)

        # 2. Decompiler XML -> WorkbookIR
        decompiler = WorkbookDecompiler.from_file(sample_twb)
        wb_ir = decompiler.to_ir()
        self.assertIsInstance(wb_ir, TableauWorkbookIR)
        self.assertEqual(wb_ir.version, "18.1")
        self.assertTrue(len(wb_ir.datasources) > 0)
        self.assertIsInstance(wb_ir.datasources[0], TableauDataSourceIR)
        self.assertTrue(len(wb_ir.worksheets) > 0)
        self.assertTrue(len(wb_ir.dashboards) > 0)

        # 3. Decompile to directory and recompile via WorkbookCompiler
        with tempfile.TemporaryDirectory() as tmp_dir:
            res = decompiler.decompile(tmp_dir)
            self.assertEqual(res["type"], "workbook")
            self.assertTrue(os.path.exists(os.path.join(tmp_dir, "workbook.yaml")))

            compiler = WorkbookCompiler(tmp_dir)
            compiler_ir = compiler.to_ir()
            self.assertIsInstance(compiler_ir, TableauWorkbookIR)
            self.assertEqual(compiler_ir.version, "18.1")
            self.assertTrue(len(compiler_ir.datasources) > 0)
            self.assertIsInstance(compiler_ir.datasources[0], TableauDataSourceIR)

            xml_str = compiler.compile()
            root = ET.fromstring(xml_str)
            self.assertEqual(root.tag, "workbook")



if __name__ == "__main__":
    unittest.main()
