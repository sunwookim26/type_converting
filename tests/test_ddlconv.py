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
    def test_rows_to_tables_rules(self):
        tables, issues = core.rows_to_tables_ex(sample_rows())
        # TB_EMPTY 는 Data Type 이 있는 컬럼이 없어서 제외
        self.assertEqual([t.name for t in tables], ["TB_ORDER", "TB_CODE"])
        self.assertEqual([c.name for c in tables[0].pk_columns], ["ORDER_ID", "ORDER_NO"])
        self.assertNotIn("NO_TYPE_COL", [c.name for c in tables[0].columns])
        reasons = [(i.table, i.column, i.reason) for i in issues]
        self.assertIn(("TB_ORDER", "NO_TYPE_COL", "Data Type 없음 → DDL 에서 제외"), reasons)
        self.assertIn(("TB_EMPTY", "", "Data Type 이 있는 컬럼이 없음 → 테이블 제외"), reasons)
        self.assertIn(("", "ORPHAN", "Table 없음 → 행 제외"), reasons)
        self.assertIn(("TB_CODE", "", "Column 없음 → 행 제외"), reasons)
        self.assertEqual(tables[0].schema, "dbo")

    def test_header_names(self):
        rows = [{"Schema": "S", "Table": "T", "Column": "A", "Data Type": "varchar", "Max Length": 30,
                 "Precision": None, "Scale": None, "PK(Y/N)": "Y"}]
        t = rows_to_tables(rows)[0]
        c = t.columns[0]
        self.assertEqual((t.schema, c.length, c.is_pk), ("S", 30, True))
        self.assertEqual(core.to_canonical(c, "oracle").length, 30)

    def test_nullable_header_and_removed_aliases(self):
        rows = [{"Table": "T", "Column": "A", "Data Type": "int", "Nullable(Y/N)": "N"},
                {"Table": "T", "Column": "B", "Data Type": "int", "Nullable(Y/N)": "Y"}]
        src = convert_rows(rows, "mssql").source_sql()
        self.assertIn("A INT NOT NULL", src)
        self.assertIn("    B INT\n", src)
        with self.assertRaises(ValueError):                 # 한글 헤더(테이블명/컬럼명/데이터타입)는 인식하지 않음
            rows_to_tables([{"테이블명": "T", "컬럼명": "A", "데이터타입": "int"}])

    def test_required_headers(self):
        with self.assertRaises(ValueError):
            rows_to_tables([{"Schema": "S", "Table": "T", "Column": "A"}])     # Data Type 헤더 없음

    def test_fill_down_option(self):
        rows = [{"Table": "T", "Column": "A", "Data Type": "int"}, {"Table": None, "Column": "B", "Data Type": "int"}]
        self.assertEqual(len(rows_to_tables(rows)[0].columns), 1)
        self.assertEqual(len(rows_to_tables(rows, fill_down_table=True)[0].columns), 2)

    def test_length_vs_precision(self):
        tables = rows_to_tables(sample_rows())
        cols = {c.name: c for c in tables[0].columns}
        self.assertEqual(core.to_canonical(cols["ORDER_NO"], "mssql").length, 20)
        self.assertIsNone(core.to_canonical(cols["MEMO"], "mssql").length)            # -1 → MAX
        # Oracle ALL_TAB_COLUMNS: TIMESTAMP(9) 는 precision 없이 scale=9
        self.assertTrue(core.to_canonical(Column("T", "TIMESTAMP", None, 9), "oracle").warnings)

    def test_nan_cells_like_pandas(self):
        rows = sample_rows()
        for r in rows:
            for k, v in r.items():
                if v is None:
                    r[k] = float("nan")
        tables = rows_to_tables(rows)
        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].columns[1].length, 20)

    def test_presto_ddl(self):
        res = convert_rows(sample_rows(), "mssql", Options(catalog="iceberg_data", schema="landing"))
        ddl = res.iceberg_ddl[0]
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.landing.tb_order", ddl)
        self.assertIn('"order" integer', ddl)
        self.assertNotIn("no_type_col", ddl)
        self.assertNotIn("varchar(", ddl)
        self.assertEqual(len(res.iceberg_ddl), 2)
        src = res.source_ddl[0]
        self.assertIn("CREATE TABLE dbo.TB_ORDER", src)
        self.assertIn("ORDER_NO VARCHAR(20) NOT NULL", src)
        self.assertIn("MEMO NVARCHAR(MAX)", src)
        self.assertIn("ORDER_DT DATETIME2(7)", src)
        self.assertIn("[Order] INT", src)
        self.assertIn("PRIMARY KEY (ORDER_ID, ORDER_NO)", src)
        excluded = [r for r in res.report if r["타겟타입"] == core.EXCLUDED]
        self.assertEqual(len(excluded), 6)          # 컬럼 1 + TB_EMPTY 컬럼 2 + 테이블 1 + 행 2
        self.assertIn("제외: 테이블 1개", res.summary())

    def test_audit_columns(self):
        res = convert_rows(sample_rows(), "mssql", Options(catalog="iceberg_data", schema="raw"))
        for ddl in res.iceberg_ddl:
            body = ddl.split("(\n", 1)[1].split("\n)\n", 1)[0].splitlines()
            self.assertEqual([ln.strip() for ln in body[:4]],               # 맨 앞 4개
                             ["btch_id varchar,", "base_dt date,", "ld_dtm timestamp,", "src_sys_cd varchar,"])
            self.assertNotIn("btch_id", body[-1])
            self.assertIn("format = 'PARQUET',\n    partitioning = ARRAY['base_dt']", ddl)
        self.assertNotIn("btch_id", res.source_sql())                     # 원천 DDL 에는 넣지 않음
        off = convert_rows(sample_rows(), "mssql", Options(audit_columns=False))
        self.assertNotIn("btch_id", off.iceberg_sql())
        spark = convert_rows(sample_rows(), "mssql", Options(), target="spark")
        self.assertIn("ld_dtm timestamp_ntz", spark.iceberg_sql())
        clash = convert_rows([{"Table": "T", "Column": "BASE_DT", "Data Type": "date"}], "mssql")
        self.assertIn("공통 적재 컬럼", clash.report[0]["확인사항"])

    def test_spark_ddl(self):
        res = convert_rows(sample_rows(), "mssql", Options(schema="landing"), target="spark")
        self.assertIn("USING iceberg", res.iceberg_ddl[0])
        self.assertIn("order_dt timestamp_ntz", res.iceberg_ddl[0])

    def test_text_inputs(self):
        csv_text = ("Schema,Table,Column,Data Type,Max Length,Precision,Scale,PK(Y/N)\n"
                    "S,T1,ID,int,,10,0,Y\nS,T1,NM,varchar,10,,,N\n")
        md_text = ("| Schema | Table | Column | Data Type | Max Length | Precision | Scale | PK(Y/N) |\n"
                   "|---|---|---|---|---|---|---|---|\n| S | T1 | ID | int | | 10 | 0 | Y |\n"
                   "| S | T1 | NM | varchar | 10 | | | N |\n")
        tsv_text = csv_text.replace(",", "\t")
        for text in (csv_text, md_text, tsv_text):
            tables = rows_to_tables(parse_table_text(text))
            self.assertEqual(len(tables), 1)
            self.assertEqual([c.name for c in tables[0].columns], ["ID", "NM"])
            self.assertEqual(tables[0].columns[1].length, 10)

    def test_header_override(self):
        rows = [{"TBL": "T", "COL": "A", "DTYPE": "int"}]
        tables = rows_to_tables(rows, {"table": "TBL", "column": "COL", "type": "DTYPE"})
        self.assertEqual(tables[0].columns[0].name, "A")

    def test_properties(self):
        props = core.parse_properties("location=s3a://b/lz\npartitioning=ARRAY['dt']")
        res = convert_rows(sample_rows(), "mssql", Options(table_properties=props))
        self.assertIn("location = 's3a://b/lz'", res.iceberg_ddl[0])
        self.assertIn("partitioning = ARRAY['dt']", res.iceberg_ddl[0])

    def test_base_dt_partition(self):
        res = convert_rows(sample_rows(), "mssql", Options(catalog="raw_x", schema="abc1"))
        for ddl in res.iceberg_ddl:
            self.assertEqual(ddl.count("partitioning = ARRAY['base_dt']"), 1)
        self.assertNotIn("partitioning", res.source_sql())                # 원천 DDL 에는 넣지 않음
        for opt in (Options(partition_by_base_dt=False), Options(audit_columns=False)):
            self.assertNotIn("partitioning", convert_rows(sample_rows(), "mssql", opt).iceberg_sql())
        own = convert_rows(sample_rows(), "mssql", Options(table_properties={"partitioning": "ARRAY['order_dt']"}))
        self.assertEqual(own.iceberg_ddl[0].count("partitioning"), 1)     # 직접 지정한 값이 우선
        self.assertIn("partitioning = ARRAY['order_dt']", own.iceberg_ddl[0])
        spark = convert_rows(sample_rows(), "mssql", Options(), target="spark")
        self.assertIn("USING iceberg\nPARTITIONED BY (base_dt)\nTBLPROPERTIES", spark.iceberg_ddl[0])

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


SYSTEM_FILES = {
    "DDL_VeevaVault.py": "veeva", "DDL_Oracle_10_2_0_5.py": "oracle", "DDL_Oracle_11_2_0_4.py": "oracle",
    "DDL_MSSQL_2012.py": "mssql", "DDL_MSSQL_2017.py": "mssql", "DDL_MSSQL_2019.py": "mssql",
    "DDL_IBM_DB2.py": "db2", "DDL_MySQL_8_4.py": "mysql", "DDL_SAP_ABAP.py": "sap_abap",
    "DDL_Maximo.py": "maximo", "DDL_Oracle_12_2_0_1.py": "oracle", "DDL_Salesforce.py": "salesforce",
}
# 시스템별 최소 샘플: (타입, Max Length, Precision, Scale) → 기대하는 Iceberg 타입
SYSTEM_SAMPLES = {
    "veeva": [("String", 100, None, None, "varchar"), ("Number", None, 10, 2, "decimal(10,2)"),
              ("DateTime", None, None, None, "timestamp with time zone")],
    "oracle": [("VARCHAR2", 100, None, None, "varchar"), ("NUMBER", None, 10, 2, "decimal(10,2)"),
               ("DATE", None, None, None, "timestamp")],
    "mssql": [("nvarchar", 100, None, None, "varchar"), ("decimal", None, 18, 4, "decimal(18,4)"),
              ("datetime2", None, 27, 7, "timestamp")],
    "db2": [("VARCHAR", 100, None, None, "varchar"), ("DECIMAL", None, 15, 2, "decimal(15,2)"),
            ("TIMESTAMP", None, None, 6, "timestamp")],
    "mysql": [("varchar", 100, None, None, "varchar"), ("int unsigned", None, 10, 0, "bigint"),
              ("datetime", None, None, None, "timestamp")],
    # SAP: 자릿수가 Max Length(LENG), 소수 자릿수가 Scale(DECIMALS) 로 들어오는 경우
    "sap_abap": [("CHAR", 10, None, None, "varchar"), ("CURR", 13, None, 2, "decimal(13,2)"),
                 ("QUAN", 13, None, 3, "decimal(13,3)"), ("UNIT", 3, None, None, "varchar"),
                 ("DATS", 8, None, None, "varchar"), ("INT4", 10, None, None, "integer")],
    # Maximo: 자릿수가 Max Length(LENGTH), 소수 자릿수가 Scale
    "maximo": [("UPPER", 25, None, None, "varchar"), ("ALN", 100, None, None, "varchar"),
               ("DATETIME", None, None, None, "timestamp"), ("AMOUNT", 10, None, 2, "decimal(10,2)"),
               ("DECIMAL", 15, None, 3, "decimal(15,3)"), ("YORN", 1, None, None, "integer"),
               ("DURATION", 8, None, 2, "double"), ("DATE", None, None, None, "date"),
               ("INTEGER", 12, None, None, "integer"), ("CRYPTO", 50, None, None, "varbinary")],
    # Salesforce: 화면 표기 Number(16, 2) = 정수 16 + 소수 2 → decimal(18,2), API 표기도 인식
    "salesforce": [("Text", 80, None, None, "varchar"), ("Number(16, 2)", None, None, None, "decimal(18,2)"),
                   ("Currency", None, 18, 2, "decimal(18,2)"), ("Checkbox", None, None, None, "boolean"),
                   ("Date", None, None, None, "date"), ("Date/Time", None, None, None, "timestamp with time zone"),
                   ("Lookup(Account)", None, None, None, "varchar"), ("reference", 18, None, None, "varchar"),
                   ("boolean", None, None, None, "boolean"), ("int", None, 9, 0, "integer")],
}


class LangflowComponentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = _install_fake_langflow()
        cls.ns = {}
        for fname in SYSTEM_FILES:
            path = os.path.join(ROOT, "langflow_component", "raw", fname)
            with open(path, encoding="utf-8") as f:
                code = f.read()
            ns = {"__name__": "lf_" + fname[:-3]}
            exec(compile(code, path, "exec"), ns)            # Langflow 처럼 코드 문자열을 실행
            cls.ns[fname] = ns

    def component(self, fname):
        ns = self.ns[fname]
        base = self.mods["langflow.custom"].Component
        classes = [v for v in ns.values() if isinstance(v, type) and issubclass(v, base) and v is not base]
        self.assertEqual(len(classes), 1)
        return classes[0]

    def make(self, metadata, fname="DDL_MSSQL_2019.py", **kw):
        params = dict(metadata=metadata, catalog="iceberg_data", schema_name="ABC1",
                      table_prefix="", target_engine="presto", time_as="time",
                      tz_as="timestamp with time zone", lowercase=True, sanitize=False, if_not_exists=True,
                      comment_source_type=False, file_format="PARQUET", table_properties="",
                      header_mapping="", only_tables="", fill_down_table=False)
        params.update(kw)
        return self.component(fname)(**params)

    def test_generated_files_are_current(self):
        rc = subprocess.call([sys.executable, os.path.join(ROOT, "tools", "build_langflow_component.py"), "--check"])
        self.assertEqual(rc, 0)

    def test_each_system_file(self):
        names = set()
        for fname, key in SYSTEM_FILES.items():
            cls = self.component(fname)
            self.assertEqual(self.ns[fname]["SOURCE_KEY"], key)
            self.assertNotIn("source_type", [i.name for i in cls.inputs])          # 원천을 묻지 않음
            names.add(cls.name)
            rows = [{"Schema": "S", "Table": "T1", "Column": f"C{i}", "Data Type": t, "Max Length": ml,
                     "Precision": p, "Scale": sc, "PK(Y/N)": "Y" if i == 0 else "N"}
                    for i, (t, ml, p, sc, _) in enumerate(SYSTEM_SAMPLES[key])]
            ice = self.make(rows, fname, schema_name="ABC").build_iceberg_ddl().text
            for i, (*_, expected) in enumerate(SYSTEM_SAMPLES[key]):
                self.assertIn(f"c{i} {expected}", ice, f"{fname}: {ice}")
        self.assertEqual(len(names), len(SYSTEM_FILES))                             # 컴포넌트 이름 중복 없음

    def test_dataframe_input(self):
        import pandas as pd
        df = self.mods["langflow.schema"].DataFrame(pd.DataFrame(sample_rows()))   # None → NaN
        comp = self.make([df])
        ice = comp.build_iceberg_ddl().text
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.abc1.tb_order", ice)
        self.assertIn("amt decimal(18,2)", ice)
        self.assertNotIn("tb_empty", ice)
        self.assertIn("NVARCHAR(100)", comp.build_source_ddl().text)
        report = comp.build_mapping_report()
        self.assertIn("확인사항", report.columns)
        self.assertIn("테이블 2개", comp.status)

    def test_data_rows_input(self):
        Data = self.mods["langflow.schema"].Data
        comp = self.make([Data(data=r) for r in sample_rows()])
        self.assertIn("tb_code", comp.build_iceberg_ddl().text)

    def test_raw_zone_naming(self):
        rows = [{"Schema": "dbo", "Table": "TABLE_TEMP", "Column": "ID", "Data Type": "int"}]
        comp = self.make(rows, "DDL_MSSQL_2017.py", catalog=" RAW_X ", schema_name="ABC")
        self.assertIn("CREATE TABLE IF NOT EXISTS raw_x.abc.table_temp (", comp.build_iceberg_ddl().text)
        comp = self.make(rows, "DDL_MSSQL_2017.py", schema_name=" abc_2 ")
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.abc_2.table_temp (", comp.build_iceberg_ddl().text)
        for bad in ("", "  ", "ABC 1.0", "a-b", "a.b", "1abc", "한글", None):
            for kw in ({"schema_name": bad}, {"catalog": bad}):
                comp = self.make(rows, "DDL_MSSQL_2017.py", **kw)
                for build in (comp.build_iceberg_ddl, comp.build_source_ddl, comp.build_mapping_report):   # 어느 출력도 흐르지 않음
                    with self.assertRaises(ValueError):
                        build()

    def test_catalog_and_schema_are_required_inputs(self):
        rows = [{"Schema": "dbo", "Table": "T", "Column": "ID", "Data Type": "int"}]
        for fname in SYSTEM_FILES:
            comp = self.make(rows, fname, catalog="", schema_name="")
            with self.assertRaisesRegex(ValueError, "카탈로그, 원천 시스템 코드.*비어"):
                comp.build_iceberg_ddl()
            del comp.catalog, comp.schema_name                                       # 값이 아예 없어도 같은 오류
            with self.assertRaisesRegex(ValueError, "비어"):
                comp.build_iceberg_ddl()

    def test_oracle_number_without_precision_source(self):
        rows = [{"Schema": "S", "Table": "T", "Column": "N0", "Data Type": "NUMBER", "Max Length": 22},
                {"Schema": "S", "Table": "T", "Column": "AMT", "Data Type": "NUMBER", "Max Length": 22,
                 "Precision": 13, "Scale": 2}]
        res = convert_rows(rows, "oracle")
        self.assertIn("N0 NUMBER,", res.source_sql())                   # 22 는 바이트 수 → 자릿수로 쓰지 않음
        self.assertIn("AMT NUMBER(13,2)", res.source_sql())

    def test_message_text_input(self):
        Message = self.mods["langflow.schema.message"].Message
        text = ("Schema,Table,Column,Data Type,Max Length,Precision,Scale,PK(Y/N)\n"
                "S,T1,ID,NUMBER,,10,0,Y\nS,T1,REG_DT,DATE,,,,N\nS,T1,NOTYPE,,,,,N\n")
        comp = self.make([Message(text=text)], "DDL_Oracle_11_2_0_4.py", catalog="raw_x", schema_name="XYZ")
        ice = comp.build_iceberg_ddl().text
        self.assertIn("CREATE TABLE IF NOT EXISTS raw_x.xyz.t1", ice)
        self.assertIn("id decimal(10,0)", ice)
        self.assertIn("reg_dt timestamp", ice)
        self.assertNotIn("notype", ice)


if __name__ == "__main__":
    unittest.main()
