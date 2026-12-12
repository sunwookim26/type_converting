"""python -m unittest discover -s tests -v"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ddlconv import model as m  # noqa: E402
from ddlconv.__main__ import main  # noqa: E402
from ddlconv.converter import convert_tables  # noqa: E402
from ddlconv.mappings import SOURCES, to_canonical  # noqa: E402
from ddlconv.model import Column, Table  # noqa: E402
from ddlconv.reader import read_tables  # noqa: E402
from ddlconv.targets import presto_iceberg  # noqa: E402
from ddlconv.targets.presto_iceberg import Options  # noqa: E402
from ddlconv.typeparse import parse_type  # noqa: E402
import make_sample  # noqa: E402


def canon(source, t, p=None, s=None):
    return to_canonical(Column("c", t, p, s), source)


def presto(source, t, p=None, s=None):
    return presto_iceberg.render_type(canon(source, t, p, s), Options())[0]


class TypeParseTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_type("NUMBER(10,2)").args, [10, 2])
        self.assertEqual(parse_type("VARCHAR2(100 BYTE)").base, "VARCHAR2")
        self.assertEqual(parse_type("VARCHAR2(100 BYTE)").args, [100])
        pt = parse_type("TIMESTAMP(6) WITH TIME ZONE")
        self.assertEqual((pt.base, pt.args), ("TIMESTAMP WITH TIME ZONE", [6]))
        self.assertTrue(parse_type("nvarchar(max)").is_max)
        self.assertEqual(parse_type("CHAR(10) FOR BIT DATA").base, "CHAR FOR BIT DATA")
        self.assertEqual(parse_type("int unsigned").base, "INT UNSIGNED")


class MappingTest(unittest.TestCase):
    def test_mssql(self):
        self.assertEqual(presto("mssql", "bit"), "boolean")
        self.assertEqual(presto("mssql", "tinyint"), "integer")
        self.assertEqual(presto("mssql", "decimal", 18, 2), "decimal(18,2)")
        self.assertEqual(presto("mssql", "decimal"), "decimal(18,0)")
        self.assertEqual(presto("mssql", "money"), "decimal(19,4)")
        self.assertEqual(presto("mssql", "float"), "double")
        self.assertEqual(presto("mssql", "float", 24), "real")
        self.assertEqual(presto("mssql", "nvarchar(max)"), "varchar")
        self.assertEqual(presto("mssql", "datetime2", 27, 7), "timestamp")
        self.assertTrue(canon("mssql", "datetime2", 27, 7).warnings)       # sys.columns 형식
        self.assertFalse(canon("mssql", "datetime2", 27, 3).warnings)
        self.assertEqual(presto("mssql", "timestamp"), "varbinary")         # rowversion
        self.assertEqual(presto("mssql", "uniqueidentifier"), "varchar")

    def test_oracle(self):
        self.assertEqual(presto("oracle", "NUMBER", 10, 2), "decimal(10,2)")
        self.assertEqual(presto("oracle", "NUMBER(10)"), "decimal(10,0)")
        c = canon("oracle", "NUMBER")
        self.assertEqual((c.precision, c.scale), (38, 10))
        self.assertTrue(c.warnings)
        self.assertEqual(presto("oracle", "NUMBER(*,2)"), "decimal(38,2)")
        self.assertEqual(presto("oracle", "NUMBER(5,-2)"), "decimal(7,0)")
        self.assertEqual(presto("oracle", "INTEGER"), "decimal(38,0)")
        self.assertEqual(presto("oracle", "DATE"), "timestamp")
        self.assertEqual(presto("oracle", "VARCHAR2(100 BYTE)"), "varchar")
        self.assertEqual(presto("oracle", "TIMESTAMP(6) WITH TIME ZONE"), "timestamp with time zone")
        self.assertEqual(presto("oracle", "BLOB"), "varbinary")

    def test_db2(self):
        self.assertEqual(presto("db2", "INTEGER"), "integer")
        self.assertEqual(presto("db2", "DECIMAL"), "decimal(5,0)")
        self.assertEqual(presto("db2", "CHAR(8) FOR BIT DATA"), "varbinary")
        self.assertEqual(presto("db2", "VARGRAPHIC", 100), "varchar")
        self.assertEqual(presto("db2", "TIMESTAMP"), "timestamp")

    def test_mysql(self):
        self.assertEqual(presto("mysql", "int unsigned"), "bigint")
        self.assertEqual(presto("mysql", "bigint unsigned"), "decimal(20,0)")
        self.assertEqual(presto("mysql", "json"), "varchar")

    def test_sap(self):
        self.assertEqual(presto("sap_abap", "DATS"), "varchar")
        self.assertEqual(presto("sap_abap", "CURR", 15, 2), "decimal(15,2)")
        self.assertEqual(presto("sap_abap", "INT4"), "integer")

    def test_veeva(self):
        self.assertEqual(presto("veeva", "Number"), "double")
        self.assertEqual(presto("veeva", "Number", 10, 2), "decimal(10,2)")
        self.assertEqual(presto("veeva", "Picklist"), "varchar")

    def test_adf(self):
        self.assertEqual(presto("adf", "Int32"), "integer")
        self.assertEqual(presto("adf", "Byte[]"), "varbinary")
        self.assertEqual(presto("adf", "Decimal", 18, 4), "decimal(18,4)")

    def test_decimal_over_38(self):
        c = canon("oracle", "NUMBER", 40, 4)
        self.assertEqual((c.precision, c.scale), (38, 2))
        self.assertTrue(c.warnings)

    def test_unknown_type(self):
        for src in SOURCES:
            c = canon(src, "NO_SUCH_TYPE")
            self.assertEqual(c.kind, m.STRING)
            self.assertTrue(c.warnings)


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.xlsx = make_sample.build(os.path.join(self.tmp, "meta.xlsx"))

    def test_reader(self):
        tables = read_tables(self.xlsx)
        self.assertEqual([t.name for t in tables], ["TB_ORDER", "TB_CODE"])
        order = tables[0]
        self.assertEqual([c.name for c in order.pk_columns], ["ORDER_ID", "ORDER_NO"])
        self.assertEqual(order.columns[1].precision, 20)

    def test_presto_ddl(self):
        tables = read_tables(self.xlsx)
        res = convert_tables(tables, "mssql", "presto", Options(catalog="iceberg_data", schema="landing"))
        ddl = res.target_ddl[0]
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.landing.tb_order", ddl)
        self.assertIn('"order" integer', ddl)          # 예약어 따옴표
        self.assertIn("format = 'PARQUET'", ddl)
        self.assertNotIn("varchar(", ddl)
        src = res.source_ddl[0]
        self.assertIn("MEMO NVARCHAR(MAX)", src)
        self.assertIn("ORDER_DT DATETIME2(7)", src)
        self.assertIn("[Order] INT", src)
        self.assertIn("PRIMARY KEY (ORDER_ID, ORDER_NO)", src)

    def test_spark_ddl(self):
        tables = read_tables(self.xlsx)
        res = convert_tables(tables, "mssql", "spark", Options(schema="landing"))
        ddl = res.target_ddl[0]
        self.assertIn("USING iceberg", ddl)
        self.assertIn("order_dt timestamp_ntz", ddl)
        self.assertIn("SET IDENTIFIER FIELDS", ddl)

    def test_cli(self):
        out = os.path.join(self.tmp, "out")
        rc = main(["-i", self.xlsx, "-s", "sqlserver", "--schema", "landing", "-o", out,
                   "--prop", "location=s3a://bucket/landing"])
        self.assertEqual(rc, 0)
        for f in ("source_ddl.sql", "iceberg_ddl.sql", "type_mapping_report.csv"):
            self.assertTrue(os.path.exists(os.path.join(out, f)))
        with open(os.path.join(out, "iceberg_ddl.sql"), encoding="utf-8") as f:
            self.assertIn("location = 's3a://bucket/landing'", f.read())


if __name__ == "__main__":
    unittest.main()
