"""DDL 점검기 테스트: python -m unittest discover -s tests -v"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ddlconv import checker as ck  # noqa: E402
from ddlconv.core import SOURCES, Options, convert_rows  # noqa: E402
import test_ddlconv as td  # noqa: E402

H = ["Schema", "Table", "Column", "Data Type", "Max Length", "Precision", "Scale", "PK(Y/N)"]


def rows(*rs):
    return [dict(zip(H, r)) for r in rs]


def msgs(result, level=None):
    return [(i.table, i.column, i.message) for i in result.issues if level is None or i.level == level]


class CheckerTest(unittest.TestCase):
    def test_converter_output_has_no_errors(self):
        # 시스템별 샘플을 변환한 DDL 은 오류가 없어야 함
        for key, samples in td.SYSTEM_SAMPLES.items():
            rs = [{"Schema": "S", "Table": "T1", "Column": f"C{i}", "Data Type": t, "Max Length": ml,
                   "Precision": p, "Scale": sc, "PK(Y/N)": "N"} for i, (t, ml, p, sc, _) in enumerate(samples)]
            ddl = convert_rows(rs, key, Options(catalog="iceberg_data", schema="raw")).iceberg_sql()
            r = ck.check(ddl)
            self.assertEqual(r.count(ck.ERROR), 0, (key, r.report_text()))
            self.assertEqual(len(r.tables), 1)
        self.assertTrue(SOURCES)

    def test_detects_same_table_from_different_schemas(self):
        ddl = convert_rows(rows(["dbo", "T_A", "ID", "int", None, None, None, "Y"],
                                ["hist", "T_A", "ID", "int", None, None, None, "Y"],
                                ["dbo", "Tab", "A", "int", None, None, None, "N"],
                                ["dbo", "TAB", "A", "int", None, None, None, "N"]),
                           "mssql", Options(catalog="c", schema="raw")).iceberg_sql()
        errs = msgs(ck.check(ddl), ck.ERROR)
        self.assertEqual(len(errs), 2)
        self.assertTrue(all("같은 이름의 테이블" in m for _, _, m in errs))

    def test_detects_duplicate_columns(self):
        ddl = convert_rows(rows(["S", "T", "Id", "int", None, None, None, "N"],
                                ["S", "T", "ID", "int", None, None, None, "N"],
                                ["S", "T", "BASE_DT", "date", None, None, None, "N"]),
                           "mssql", Options(catalog="c", schema="raw")).iceberg_sql()
        errs = msgs(ck.check(ddl), ck.ERROR)
        self.assertIn(("c.raw.t", "id", "컬럼 이름 중복 ('id' 와 같음)"), errs)
        self.assertTrue(any(c == "base_dt" for _, c, _ in errs))          # 공통 적재 컬럼과 충돌

    def test_type_rules(self):
        cases = {
            "tinyint": ck.ERROR, "smallint": ck.ERROR, "char(3)": ck.ERROR, "decimal(40,2)": ck.ERROR,
            "decimal(5,6)": ck.ERROR, "timestamp(3)": ck.WARN, "foo": ck.ERROR, "varchar(10)": ck.WARN,
            "timestamp(6)": ck.WARN, "decimal": ck.WARN, "time": ck.INFO, "timestamp with time zone": ck.INFO,
        }
        for t, level in cases.items():
            self.assertEqual(ck.check_type(t)[0], level, t)
        for t in ("integer", "bigint", "varchar", "decimal(38,10)", "date", "timestamp", "boolean", "varbinary",
                  "double", "real"):
            self.assertIsNone(ck.check_type(t), t)

    def test_parsing_edge_cases(self):
        ddl = """-- 주석; 세미콜론
CREATE TABLE IF NOT EXISTS c.s."my tbl" (
    "order" integer COMMENT 'it''s; ok',
    amt decimal(18, 2),
    "a""b" varchar
)
WITH (format = 'PARQUET', partitioning = ARRAY['amt']);
SELECT 1;
CREATE TABLE broken (a int"""
        r = ck.check(ddl, check_audit=False)
        self.assertEqual([t.display for t in r.tables], ['c.s.my tbl'])
        self.assertEqual([c.name for c in r.tables[0].columns], ["order", "amt", 'a"b'])
        self.assertEqual(r.tables[0].columns[1].type_text, "decimal(18, 2)")
        self.assertTrue(any("구문 해석 실패" in m for _, _, m in msgs(r, ck.ERROR)))
        self.assertTrue(any("CREATE TABLE 문이 아니라" in m for _, _, m in msgs(r, ck.INFO)))

    def test_reserved_and_special_names(self):
        r = ck.check("CREATE TABLE IF NOT EXISTS c.s.t (order int, select int, a$b int) WITH (format='PARQUET');",
                     check_audit=False)
        errs = [c for _, c, _ in msgs(r, ck.ERROR)]
        self.assertEqual(sorted(errs), ["a$b", "order", "select"])

    def test_audit_columns(self):
        ok = ck.check("CREATE TABLE IF NOT EXISTS c.s.t (btch_id varchar, base_dt date, "
                      "ld_dtm timestamp, src_sys_cd varchar, a int) WITH (format='PARQUET');")
        self.assertEqual(ok.count(ck.WARN), 0)
        tail = ck.check("CREATE TABLE IF NOT EXISTS c.s.t (a int, btch_id varchar, base_dt date, "
                        "ld_dtm timestamp, src_sys_cd varchar) WITH (format='PARQUET');")
        self.assertTrue(any("맨 앞에 순서대로" in m for _, _, m in msgs(tail, ck.WARN)))   # 맨 뒤면 경고
        p6 = ck.check("CREATE TABLE IF NOT EXISTS c.s.t (btch_id varchar, base_dt date, "
                      "ld_dtm timestamp(6), src_sys_cd varchar, a int) WITH (format='PARQUET');")
        self.assertTrue(any("timestamp(6)" in m for _, _, m in msgs(p6, ck.WARN)))
        missing = ck.check("CREATE TABLE IF NOT EXISTS c.s.t (a int) WITH (format='PARQUET');")
        self.assertTrue(any("공통 적재 컬럼 없음" in m for _, _, m in msgs(missing, ck.WARN)))
        self.assertEqual(ck.check("CREATE TABLE IF NOT EXISTS c.s.t (a int);", check_audit=False).count(ck.WARN), 0)

    def test_converter_audit_columns_clean(self):
        ddl = convert_rows(rows(*[["S", f"T{i}", "A", "int", None, None, None, "N"] for i in range(5)]),
                           "mssql", Options(catalog="c", schema="raw")).iceberg_sql()
        self.assertNotIn("timestamp(", ddl)
        r = ck.check(ddl)
        self.assertEqual(r.count(ck.ERROR) + r.count(ck.WARN), 0, r.report_text())

    def test_drop_error_tables(self):
        ddl = ("CREATE TABLE IF NOT EXISTS c.s.good (a int) WITH (format='PARQUET');\n"
               "CREATE TABLE IF NOT EXISTS c.s.bad (a tinyint) WITH (format='PARQUET');")
        r = ck.check(ddl, check_audit=False)
        self.assertIn("c.s.bad", r.ddl(drop_error_tables=False))
        out = r.ddl(drop_error_tables=True)
        self.assertIn("c.s.good", out)
        self.assertNotIn("c.s.bad", out)
        self.assertTrue(r.report_text().startswith("❌"))

    def test_ddl_header_summary(self):
        res = convert_rows(rows(["dbo", "T_A", "ID", "int", None, None, None, "N"],
                                ["dbo", "T_B", "X", None, None, None, None, "N"],
                                ["dbo", "T_C", "Y", "", None, None, None, "N"],
                                ["dbo", "T_D", "Z", "bigint", None, None, None, "N"]),
                           "mssql", Options(catalog="c", schema="raw"))
        for sql in (res.iceberg_sql(), res.source_sql()):
            self.assertTrue(sql.startswith("-- 총 테이블 4개 | 생성 2개 | 제외 2개\n-- 제외 테이블: T_B, T_C\n"), sql[:120])
        self.assertFalse(res.iceberg_sql(with_header=False).startswith("--"))
        self.assertEqual(ck.check(res.iceberg_sql()).count(ck.ERROR), 0)
        ok = convert_rows(rows(["dbo", "T_A", "ID", "int", None, None, None, "N"]), "mssql")
        self.assertIn("-- 제외 테이블: 없음", ok.iceberg_sql())

    def test_na_is_blank(self):
        res = convert_rows(rows(["dbo", "T_A", "ID", "int", None, None, None, "N"],
                                ["dbo", "T_A", "X", "#N/A", None, None, None, "N"],
                                ["dbo", "T_A", "Y", " n/a ", None, None, None, "N"],
                                ["dbo", "#N/A", "Z", "int", None, None, None, "N"],
                                ["dbo", "T_B", "N/A", "int", None, None, None, "N"],
                                ["dbo", "T_C", "W", "N/A", None, None, None, "N"],
                                ["dbo", "T_D", "V", "int", "#N/A", "N/A", "n/a", "N"]),
                           "mssql", Options(catalog="c", schema="raw"))
        sql = res.iceberg_sql()
        # Data Type 만 빈 칸 취급: T_C 제외, T_A 의 X·Y 컬럼 제외
        self.assertIn("-- 총 테이블 5개 | 생성 4개 | 제외 1개\n-- 제외 테이블: T_C\n", sql)
        self.assertIn("id integer", sql)
        self.assertNotIn("    x ", sql)
        self.assertNotIn("    y ", sql)
        self.assertIn('."#n/a" (', sql)                                  # Table 칸의 #N/A 는 그대로 이름
        self.assertIn('"n/a" integer', sql)                              # Column 칸의 N/A 도 그대로
        self.assertIn("v integer", sql)                                  # Max Length 등의 N/A 는 기존 처리

    def test_empty(self):
        self.assertEqual(msgs(ck.check(""), ck.ERROR), [("", "", "DDL 이 비어 있음")])


class CheckerComponentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = td._install_fake_langflow()
        cls.ns = {}
        for fname in ("raw/DDL_Checker.py", "raw/DDL_MSSQL_2019.py", "DDL_SaveToSql.py"):
            path = os.path.join(ROOT, "langflow_component", fname)
            with open(path, encoding="utf-8") as f:
                ns = {"__name__": "lf_" + fname[:-3]}
                exec(compile(f.read(), path, "exec"), ns)
            cls.ns[os.path.basename(fname)] = ns

    def test_chain_converter_to_checker(self):
        conv = self.ns["DDL_MSSQL_2019.py"]["SourceToIcebergDDLMSSQL2019"](
            metadata=[{"Schema": "dbo", "Table": "T_A", "Column": "ID", "Data Type": "int"},
                      {"Schema": "hist", "Table": "T_A", "Column": "ID", "Data Type": "int"}],
            catalog="iceberg_data", schema_name="ABC", table_prefix="", target_engine="presto", time_as="time",
            tz_as="timestamp with time zone", lowercase=True, sanitize=False, if_not_exists=True,
            comment_source_type=False, file_format="PARQUET", table_properties="", header_mapping="",
            only_tables="", fill_down_table=False, audit_columns=True)
        msg = conv.build_iceberg_ddl()                                   # Message
        Checker = self.ns["DDL_Checker.py"]["IcebergDDLChecker"]
        chk = Checker(ddl=msg.text, check_audit=True, show_info=True, drop_error_tables=True)
        report = chk.build_report().text
        self.assertTrue(report.startswith("❌"), report)
        self.assertIn("같은 이름의 테이블", report)
        self.assertIn("오류 1", chk.status)
        self.assertEqual(chk.build_ddl().text.count("CREATE TABLE"), 0)    # 오류 테이블(같은 이름 2개) 제외
        table = chk.build_table()
        self.assertIn("내용", table.columns)

    def test_clean_ddl_passes(self):
        Message = self.mods["langflow.schema.message"].Message
        ddl = ("CREATE TABLE IF NOT EXISTS c.s.t (btch_id varchar, base_dt date, ld_dtm timestamp, "
               "src_sys_cd varchar, a integer) WITH (format = 'PARQUET');")
        chk = self.ns["DDL_Checker.py"]["IcebergDDLChecker"](ddl=Message(text=ddl), check_audit=True,
                                                             show_info=True, drop_error_tables=False)
        self.assertTrue(chk.build_report().text.startswith("✅"))
        self.assertIn("CREATE TABLE IF NOT EXISTS c.s.t", chk.build_ddl().text)

    def test_save_file(self):
        import pandas as pd
        import tempfile
        Message = self.mods["langflow.schema.message"].Message
        DataFrame = self.mods["langflow.schema"].DataFrame
        Save = self.ns["DDL_SaveToSql.py"]["SaveDDLFile"]
        ddl = "-- 총 테이블 1개\nCREATE TABLE IF NOT EXISTS raw_x.abc.t (\n    a integer COMMENT '한글'\n);"
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, "sub")
            s = Save(text=Message(text=ddl), folder=folder, file_name="abc:ddl.sql", add_timestamp=False,
                     table=DataFrame(pd.DataFrame([{"테이블명": "T", "컬럼명": "A"}])))
            msg = s.save().text
            self.assertIn("CREATE TABLE 1개", msg)
            with open(os.path.join(folder, "abc_ddl.sql"), encoding="utf-8") as f:
                self.assertEqual(f.read(), ddl + "\n")
            with open(os.path.join(folder, "abc_ddl.csv"), encoding="utf-8-sig") as f:
                self.assertEqual(f.read().splitlines()[0], "테이블명,컬럼명")
            s2 = Save(text=ddl, folder=folder, file_name="x.sql", add_timestamp=True, table=None)
            s2.save()
            self.assertTrue(any(n.startswith("x_") and n.endswith(".sql") for n in os.listdir(folder)))
            with self.assertRaises(ValueError):
                Save(text="", folder=folder, file_name="y.sql", add_timestamp=False, table=None).save()

    def test_constants_match_converter(self):
        from ddlconv import core
        ns = self.ns["DDL_Checker.py"]
        self.assertEqual(ns["PRESTO_RESERVED"], core.PRESTO_RESERVED)
        self.assertEqual(ns["AUDIT_COLUMNS"], core.AUDIT_COLUMNS)


if __name__ == "__main__":
    unittest.main()
