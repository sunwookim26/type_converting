"""python -m unittest discover -s tests -v"""
import os
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ddlconv import core  # noqa: E402
from ddlconv.__main__ import main as cli_main  # noqa: E402
from ddlconv.core import Column, Options, convert_rows, parse_table_text, rows_to_tables  # noqa: E402
import make_sample  # noqa: E402

HEADER = make_sample.HEADER


def sample_rows():
    return [dict(zip(HEADER, r)) for r in make_sample.MSSQL_ROWS]


def canon(source, t, p=None, s=None):
    return core.to_canonical(Column("c", t, p, s), source)


def presto(source, t, p=None, s=None):
    return core.presto_type(canon(source, t, p, s), Options())[0]


class TypeTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(core.parse_type("NUMBER(10,2)").args, [10, 2])
        self.assertEqual(core.parse_type("VARCHAR2(100 BYTE)").args, [100])
        pt = core.parse_type("TIMESTAMP(6) WITH TIME ZONE")
        self.assertEqual((pt.base, pt.args), ("TIMESTAMP WITH TIME ZONE", [6]))
        self.assertTrue(core.parse_type("nvarchar(max)").is_max)
        self.assertEqual(core.parse_type("CHAR(10) FOR BIT DATA").base, "CHAR FOR BIT DATA")

    def test_blank_and_int(self):
        self.assertTrue(core.is_blank(float("nan")))
        self.assertIsNone(core.to_int(float("nan")))
        self.assertEqual(core.to_int(18.0), 18)
        self.assertEqual(core.to_int("10"), 10)

    def test_mssql(self):
        self.assertEqual(presto("mssql", "bit"), "boolean")
        self.assertEqual(presto("mssql", "tinyint"), "integer")
        self.assertEqual(presto("mssql", "decimal", 18, 2), "decimal(18,2)")
        self.assertEqual(presto("mssql", "decimal"), "decimal(18,0)")
        self.assertEqual(presto("mssql", "money"), "decimal(19,4)")
        self.assertEqual(presto("mssql", "float"), "double")
        self.assertEqual(presto("mssql", "float", 24), "real")
        self.assertEqual(presto("mssql", "nvarchar(max)"), "varchar")
        self.assertTrue(canon("mssql", "datetime2", 27, 7).warnings)
        self.assertFalse(canon("mssql", "datetime2", 27, 3).warnings)
        self.assertEqual(presto("mssql", "timestamp"), "varbinary")

    def test_oracle(self):
        self.assertEqual(presto("oracle", "NUMBER", 10, 2), "decimal(10,2)")
        self.assertEqual(presto("oracle", "NUMBER(10)"), "decimal(10,0)")
        c = canon("oracle", "NUMBER")
        self.assertEqual((c.precision, c.scale), (38, 10))
        self.assertTrue(c.warnings)
        self.assertEqual(presto("oracle", "NUMBER(*,2)"), "decimal(38,2)")
        self.assertEqual(presto("oracle", "NUMBER(5,-2)"), "decimal(7,0)")
        self.assertEqual(presto("oracle", "INT"), "decimal(38,0)")
        self.assertEqual(presto("oracle", "DATE"), "timestamp")
        self.assertEqual(presto("oracle", "TIMESTAMP(6) WITH TIME ZONE"), "timestamp with time zone")

    def test_others(self):
        self.assertEqual(presto("db2", "DECIMAL"), "decimal(5,0)")
        self.assertEqual(presto("db2", "CHAR(8) FOR BIT DATA"), "varbinary")
        self.assertEqual(presto("mysql", "int unsigned"), "bigint")
        self.assertEqual(presto("mysql", "bigint unsigned"), "decimal(20,0)")
        self.assertEqual(presto("sap_abap", "DATS"), "varchar")
        self.assertEqual(presto("sap_abap", "CURR", 15, 2), "decimal(15,2)")
        self.assertEqual(presto("veeva", "Number"), "double")
        self.assertEqual(presto("adf", "Int32"), "integer")
        self.assertEqual(presto("sqlserver", "int"), "integer")       # 원천 별칭

    def test_decimal_over_38(self):
        c = canon("oracle", "NUMBER", 40, 4)
        self.assertEqual((c.precision, c.scale), (38, 2))

    def test_unknown_type(self):
        for src in core.SOURCES:
            c = canon(src, "NO_SUCH_TYPE")
            self.assertEqual(c.kind, core.STRING)
            self.assertTrue(c.warnings)


class ConvertTest(unittest.TestCase):
    def test_rows_to_tables(self):
        tables = rows_to_tables(sample_rows())
        self.assertEqual([t.name for t in tables], ["TB_ORDER", "TB_CODE"])
        self.assertEqual([c.name for c in tables[0].pk_columns], ["ORDER_ID", "ORDER_NO"])

    def test_nan_cells_like_pandas(self):
        rows = sample_rows()
        for r in rows:
            for k, v in r.items():
                if v is None:
                    r[k] = float("nan")
        tables = rows_to_tables(rows)
        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].columns[1].precision, 20)

    def test_presto_ddl(self):
        res = convert_rows(sample_rows(), "mssql", Options(catalog="iceberg_data", schema="landing"))
        ddl = res.iceberg_ddl[0]
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.landing.tb_order", ddl)
        self.assertIn('"order" integer', ddl)
        self.assertIn("format = 'PARQUET'", ddl)
        self.assertNotIn("varchar(", ddl)
        src = res.source_ddl[0]
        self.assertIn("MEMO NVARCHAR(MAX)", src)
        self.assertIn("ORDER_DT DATETIME2(7)", src)
        self.assertIn("[Order] INT", src)
        self.assertIn("PRIMARY KEY (ORDER_ID, ORDER_NO)", src)

    def test_spark_ddl(self):
        res = convert_rows(sample_rows(), "mssql", Options(schema="landing"), target="spark")
        self.assertIn("USING iceberg", res.iceberg_ddl[0])
        self.assertIn("order_dt timestamp_ntz", res.iceberg_ddl[0])

    def test_text_inputs(self):
        csv_text = "테이블명,컬럼명,데이터타입,scale,precision,pk여부\nT1,ID,int,,,Y\n,NM,varchar,,10,\n"
        md_text = ("| 테이블명 | 컬럼명 | 데이터타입 | scale | precision | pk여부 |\n"
                   "|---|---|---|---|---|---|\n| T1 | ID | int | | | Y |\n| | NM | varchar | | 10 | |\n")
        tsv_text = csv_text.replace(",", "\t")
        for text in (csv_text, md_text, tsv_text):
            tables = rows_to_tables(parse_table_text(text))
            self.assertEqual(len(tables), 1)
            self.assertEqual([c.name for c in tables[0].columns], ["ID", "NM"])
            self.assertEqual(tables[0].columns[1].precision, 10)

    def test_header_override(self):
        rows = [{"TBL": "T", "COL": "A", "DTYPE": "int"}]
        tables = rows_to_tables(rows, {"table": "TBL", "column": "COL", "type": "DTYPE"})
        self.assertEqual(tables[0].columns[0].name, "A")

    def test_properties(self):
        props = core.parse_properties("location=s3a://b/lz\npartitioning=ARRAY['dt']")
        res = convert_rows(sample_rows(), "mssql", Options(table_properties=props))
        self.assertIn("location = 's3a://b/lz'", res.iceberg_ddl[0])
        self.assertIn("partitioning = ARRAY['dt']", res.iceberg_ddl[0])

    def test_cli(self):
        tmp = tempfile.mkdtemp()
        xlsx = make_sample.build(os.path.join(tmp, "meta.xlsx"))
        out = os.path.join(tmp, "out")
        self.assertEqual(cli_main(["-i", xlsx, "-s", "mssql", "--schema", "landing", "-o", out]), 0)
        with open(os.path.join(out, "iceberg_ddl.sql"), encoding="utf-8") as f:
            self.assertIn("landing.tb_order", f.read())


# ---- Langflow 컴포넌트 (langflow 를 흉내 낸 가짜 모듈로 실행) ------------------------------

def _install_fake_langflow():
    import pandas as pd

    class Component:
        def __init__(self, **kw):
            for k, v in kw.items():
                setattr(self, k, v)
            self.status = None

    class _In:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Data:
        def __init__(self, data=None, text=None):
            self.data = dict(data or {})
            if text is not None:
                self.data["text"] = text

    class Message:
        def __init__(self, text=""):
            self.text = text

    class DataFrame(pd.DataFrame):
        pass

    mods = {name: types.ModuleType(name) for name in
            ["langflow", "langflow.custom", "langflow.io", "langflow.schema", "langflow.schema.message"]}
    mods["langflow.custom"].Component = Component
    for n in ["BoolInput", "DropdownInput", "HandleInput", "MessageTextInput", "MultilineInput", "Output"]:
        setattr(mods["langflow.io"], n, type(n, (_In,), {}))
    mods["langflow.schema"].Data = Data
    mods["langflow.schema"].DataFrame = DataFrame
    mods["langflow.schema.message"].Message = Message
    sys.modules.update(mods)
    return mods


class LangflowComponentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = _install_fake_langflow()
        path = os.path.join(ROOT, "langflow_component", "SourceToIcebergDDL.py")
        with open(path, encoding="utf-8") as f:
            code = f.read()
        ns = {"__name__": "lf_component"}
        exec(compile(code, path, "exec"), ns)            # Langflow 처럼 코드 문자열을 실행
        cls.ns = ns

    def make(self, metadata, **kw):
        params = dict(metadata=metadata, source_type="mssql", catalog="iceberg_data", schema_name="landing",
                      table_prefix="", target_engine="presto", time_as="time",
                      tz_as="timestamp with time zone", lowercase=True, sanitize=False, if_not_exists=True,
                      comment_source_type=False, file_format="PARQUET", table_properties="",
                      header_mapping="", only_tables="")
        params.update(kw)
        return self.ns["SourceToIcebergDDL"](**params)

    def test_generated_file_is_current(self):
        rc = subprocess.call([sys.executable, os.path.join(ROOT, "tools", "build_langflow_component.py"), "--check"])
        self.assertEqual(rc, 0)

    def test_dataframe_input(self):
        import pandas as pd
        df = self.mods["langflow.schema"].DataFrame(pd.DataFrame(sample_rows()))   # None → NaN
        comp = self.make([df])
        ice = comp.build_iceberg_ddl().text
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.landing.tb_order", ice)
        self.assertIn("amt decimal(18,2)", ice)
        self.assertIn("NVARCHAR(100)", comp.build_source_ddl().text)
        report = comp.build_mapping_report()
        self.assertEqual(len(report), len(make_sample.MSSQL_ROWS))
        self.assertIn("확인사항", report.columns)
        self.assertIn("테이블 2개", comp.status)

    def test_data_rows_input(self):
        Data = self.mods["langflow.schema"].Data
        comp = self.make([Data(data=r) for r in sample_rows()])
        self.assertIn("tb_code", comp.build_iceberg_ddl().text)

    def test_message_text_input(self):
        Message = self.mods["langflow.schema.message"].Message
        text = "테이블명,컬럼명,데이터타입,scale,precision,pk여부\nT1,ID,NUMBER,0,10,Y\n,REG_DT,DATE,,,\n"
        comp = self.make([Message(text=text)], source_type="oracle", catalog="", schema_name="")
        ice = comp.build_iceberg_ddl().text
        self.assertIn("CREATE TABLE IF NOT EXISTS t1", ice)
        self.assertIn("id decimal(10,0)", ice)
        self.assertIn("reg_dt timestamp", ice)

    def test_data_text_input(self):
        Data = self.mods["langflow.schema"].Data
        md = ("| 테이블명 | 컬럼명 | 데이터타입 | precision | scale | pk여부 |\n|---|---|---|---|---|---|\n"
              "| T1 | A | int | | | Y |\n")
        comp = self.make(Data(text=md))
        self.assertIn("a integer", comp.build_iceberg_ddl().text)


if __name__ == "__main__":
    unittest.main()
