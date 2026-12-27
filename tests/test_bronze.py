"""python -m unittest tests.test_bronze -v   (type_converting 폴더에서)"""
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bronzeddl.core import (  # noqa: E402
    ERROR, INFO, WARN, DDLOptions, build_ddl, parse_table_text, validate_rows, validate_type,
)

H = ["테이블명", "컬럼명", "데이터타입", "Precision", "Scale"]


def rows(*data, headers=H):
    return [dict(zip(headers, d)) for d in data]


def levels(res):
    return [(i.level, i.column, i.message) for i in res.issues]


class TypeTest(unittest.TestCase):
    def ok(self, raw, expect, p=None, s=None, level=None):
        t, msgs = validate_type(raw, p, s)
        self.assertEqual(t, expect, (raw, msgs))
        if level:
            self.assertIn(level, [m[0] for m in msgs], (raw, msgs))
        else:
            self.assertFalse([m for m in msgs if m[0] in (ERROR, WARN)], (raw, msgs))

    def bad(self, raw, p=None, s=None, contains=""):
        t, msgs = validate_type(raw, p, s)
        self.assertIsNone(t, (raw, t))
        self.assertTrue(any(m[0] == ERROR and contains in m[1] for m in msgs), (raw, msgs))

    def test_presto_types(self):
        for raw, exp in [("varchar", "varchar"), ("VARCHAR", "varchar"), ("integer", "integer"), ("bigint", "bigint"),
                         ("boolean", "boolean"), ("double", "double"), ("real", "real"), ("date", "date"),
                         ("timestamp", "timestamp"), ("varbinary", "varbinary"), (" Date ", "date")]:
            self.ok(raw, exp)
        self.ok("int", "integer", level=INFO)
        self.ok("timestamp with time zone", "timestamp with time zone", level=INFO)
        self.ok("time", "time", level=INFO)
        self.ok("array(varchar)", "array(varchar)", level=INFO)

    def test_auto_fixed(self):
        self.ok("varchar(20)", "varchar", level=WARN)
        self.ok("timestamp(6)", "timestamp", level=WARN)
        self.ok("timestamp(3) with time zone", "timestamp with time zone", level=WARN)
        self.ok("double precision", "double", level=WARN)

    def test_not_presto_or_iceberg(self):
        for raw, hint in [("string", "varchar"), 
                          ("smallint", "integer"), ("tinyint", "integer"), ("float", "real"), ("number", "decimal"),
                          ("numeric(10,2)", "decimal"), ("datetime", "timestamp"), ("bool", "boolean"),
                          ("timestamptz", "timestamp with time zone"), ("blob", "varbinary"), ("json", "varchar")]:
            self.bad(raw, contains=hint)
        self.bad("interval day to second")
        self.bad("foo")
        self.bad("")
        self.bad("bigint(20)", contains="괄호")

    def test_decimal(self):
        self.ok("decimal", "decimal(18,2)", 18, 2)
        self.ok("decimal", "decimal(18,2)", 18.0, "2")
        self.ok("decimal(18,2)", "decimal(18,2)")
        self.ok("decimal(10)", "decimal(10,0)")
        self.ok("decimal", "decimal(10,0)", 10, None, level=INFO)
        self.ok("decimal(10,2)", "decimal(10,2)", 12, 2, level=WARN)     # 데이터타입 값 우선
        self.bad("decimal", contains="Precision 이 없음")
        self.bad("decimal", 40, 2, contains="1~38")
        self.bad("decimal", 0, 0, contains="1~38")
        self.bad("decimal", 10, 11, contains="Scale")
        self.bad("decimal", "abc", 2, contains="정수가 아님")
        self.bad("decimal(a,b)", contains="형식")

    def test_ignored_precision(self):
        t, msgs = validate_type("varchar", 50, None)
        self.assertEqual(t, "varchar")
        self.assertEqual(msgs[0][0], INFO)


class ValidateTest(unittest.TestCase):
    def test_names_and_duplicates(self):
        res = validate_rows(rows(["brz_a", "id", "bigint", None, None],
                                 ["brz_a", "ID", "bigint", None, None],
                                 ["brz_a", "order", "integer", None, None],
                                 ["brz_a", "주문번호", "varchar", None, None],
                                 ["brz_a", "1col", "varchar", None, None],
                                 ["brz_a", "my col", "varchar", None, None],
                                 ["brz_a", "Upd_Dtm", "timestamp", None, None]))
        msgs = levels(res)
        self.assertIn((ERROR, "ID", "컬럼명 중복 (2행과 같음)"), msgs)
        for col in ("order", "주문번호", "1col", "my col"):
            self.assertTrue(any(lv == ERROR and c == col for lv, c, _ in msgs), col)
        self.assertTrue(any(lv == WARN and c == "Upd_Dtm" for lv, c, _ in msgs))

    def test_missing_values_and_blank_rows(self):
        res = validate_rows(rows(["brz_a", "id", "bigint", None, None],
                                 [None, None, None, None, None],
                                 [float("nan"), float("nan"), float("nan"), float("nan"), float("nan")],
                                 ["", "x", "varchar", None, None],
                                 ["brz_a", "", "varchar", None, None],
                                 ["brz_a", "y", None, None, None]))
        self.assertEqual(len(res.columns), 2)
        errs = [i for i in res.issues if i.level == ERROR]
        self.assertEqual([i.row_no for i in errs], [5, 6, 7])

    def test_header_error(self):
        res = validate_rows([{"테이블": "a", "컬럼": "b"}])
        self.assertIn("필수 헤더가 없음", res.report_text())
        self.assertIn("DataType", res.header_error)

    def test_header_aliases_and_override(self):
        r = rows(["brz_a", "id", "bigint"], headers=["Table", "Column", "Data Type"])
        self.assertEqual(validate_rows(r).count(ERROR), 0)
        r = rows(["brz_a", "id", "bigint"], headers=["TBL_NM", "COL_NM", "TYP"])
        self.assertEqual(validate_rows(r, {"table": "TBL_NM", "column": "COL_NM", "type": "TYP"}).count(ERROR), 0)

    def test_schema_in_table_name(self):
        res = validate_rows(rows(["bronze.brz_a", "id", "bigint", None, None]))
        self.assertEqual(res.columns[0].schema, "bronze")
        self.assertEqual(res.columns[0].table, "brz_a")

    def test_audit_collision(self):
        r = rows(["brz_a", "base_dt", "date", None, None])
        self.assertEqual(validate_rows(r).count(ERROR), 0)
        self.assertEqual(validate_rows(r, audit_columns=True).count(ERROR), 2)  # 컬럼 + 테이블 제외

    def test_clean_rows(self):
        res = validate_rows(rows(["brz_a", "amt", "decimal", 18, 2], ["brz_a", "nm", "varchar(10)", None, None],
                                 ["brz_a", "q", "smallint", None, None]))
        clean = res.clean_rows()
        self.assertEqual([c["DataType"] for c in clean], ["decimal(18,2)", "varchar", "smallint"])
        self.assertEqual([c["검증"] for c in clean], ["정상", WARN, ERROR])
        # 정리된 데이터를 그대로 DDL 입력으로
        self.assertIn("amt decimal(18,2)", build_ddl(clean, DDLOptions(skip_error_tables=False)).sql())

    def test_text_input(self):
        txt = "테이블명,컬럼명,데이터타입,Precision,Scale\nbrz_a,id,bigint,,\nbrz_a,amt,decimal,18,2\n"
        self.assertEqual(len(validate_rows(parse_table_text(txt)).columns), 2)
        md = "| 테이블명 | 컬럼명 | 데이터타입 |\n|---|---|---|\n| brz_a | id | bigint |"
        self.assertEqual(len(validate_rows(parse_table_text(md)).columns), 1)


class DDLTest(unittest.TestCase):
    R = rows(["brz_order", "order_no", "varchar", None, None],
             ["brz_order", "amt", "decimal", 18, 2],
             ["brz_order", "Order_Dt", "timestamp(6)", None, None],
             ["brz_cust", "cust_id", "bigint", None, None],
             ["brz_cust", "grade", "smallint", None, None])

    def test_ddl(self):
        res = build_ddl(self.R, DDLOptions(catalog="iceberg_data", schema="bronze"))
        sql = res.sql()
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.bronze.brz_order (", sql)
        self.assertIn("    amt decimal(18,2),", sql)
        self.assertIn("    order_dt timestamp\n)", sql)
        self.assertIn("format = 'PARQUET'", sql)
        self.assertNotIn("brz_cust", sql)                          # 오류 테이블 제외
        self.assertEqual(res.skipped, [("bronze.brz_cust", "검증 오류 있음 (grade: 'smallint': Presto Iceberg 타입이 아님 → integer)")])

    def test_keep_error_tables(self):
        sql = build_ddl(self.R, DDLOptions(skip_error_tables=False)).sql()
        self.assertIn("-- 주의: 오류 컬럼 제외됨 (grade(6행))", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS brz_cust (\n    cust_id bigint\n)", sql)

    def test_options(self):
        r = rows(["brz_a", "id", "bigint", None, None, "아이디", "Y", "주문's"],
                 headers=H + ["컬럼한글명", "PK", "테이블한글명"])
        sql = build_ddl(r, DDLOptions(schema="bronze", audit_columns=True, if_not_exists=False,
                                      table_properties="format_version=2\npartitioning=ARRAY['id']")).sql()
        self.assertIn("-- PK: id", sql)
        self.assertIn("CREATE TABLE bronze.brz_a (", sql)
        self.assertIn("    btch_id varchar,\n    base_dt date,\n    ld_dtm timestamp,\n    src_sys_cd varchar,\n"
                      "    id bigint COMMENT '아이디'\n)", sql)
        self.assertIn("COMMENT '주문''s'", sql)
        self.assertIn("format_version = 2", sql)
        self.assertIn("partitioning = ARRAY['id']", sql)

    def test_design_template_xlsx(self):
        """several_codes/bronze_design_template 의 예시 행으로 생성"""
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl 없음")
        path = os.path.join(ROOT, "..", "bronze_design_template", "bronze_design_template.xlsx")
        if not os.path.exists(path):
            self.skipTest("양식 없음")
        ws = openpyxl.load_workbook(path)["컬럼"]
        vals = list(ws.iter_rows(values_only=True))
        data = [dict(zip(vals[0], r)) for r in vals[1:] if r[0]]
        res = build_ddl(data)
        self.assertEqual(res.validation.count(ERROR), 0, res.validation.report_text())
        self.assertIn("active_yn boolean COMMENT '사용여부'", res.sql())


def install_fake_langflow():
    import pandas as pd

    class Component:
        def __init__(self, **kw):
            self.__dict__.update(kw)
            self.status = None

    class _In:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Message:
        def __init__(self, text=""):
            self.text = text

    class Data:
        def __init__(self, data=None, text=None):
            self.data = dict(data or {})
            if text is not None:
                self.data["text"] = text

    class DataFrame(pd.DataFrame):
        pass

    mods = {n: types.ModuleType(n) for n in
            ["langflow", "langflow.custom", "langflow.io", "langflow.schema", "langflow.schema.message"]}
    mods["langflow.custom"].Component = Component
    for n in ["BoolInput", "HandleInput", "IntInput", "MessageTextInput", "MultilineInput", "Output", "DropdownInput"]:
        setattr(mods["langflow.io"], n, type(n, (_In,), {}))
    mods["langflow.schema"].DataFrame = DataFrame
    mods["langflow.schema"].Data = Data
    mods["langflow.schema.message"].Message = Message
    sys.modules.update(mods)
    return mods


class ComponentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pandas  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("pandas 없음")
        cls.mods = install_fake_langflow()
        cls.ns = {}
        for f in ("Bronze_Validator.py", "Bronze_DDL.py"):
            path = os.path.join(ROOT, "langflow_component", "bronze", f)
            ns = {"__name__": "lf_" + f[:-3]}
            with open(path, encoding="utf-8") as fh:
                exec(compile(fh.read(), path, "exec"), ns)
            cls.ns[f] = ns

    def test_validator_only(self):
        """검증 컴포넌트: 설정 없이 Parse File 결과만 연결"""
        import pandas as pd
        DataFrame = self.mods["langflow.schema"].DataFrame
        df = DataFrame(pd.DataFrame(LogicalDesignHeaderTest.R + rows(
            ["bronze", "brz_cust", "grade", 1, "N", "N", "Y", "smallint", None, None, None], headers=NEW_H)))
        V = self.ns["Bronze_Validator.py"]["BronzeTypeValidator"]
        v = V(metadata=[df])
        report = v.build_report().text
        self.assertTrue(report.startswith("❌"))
        self.assertIn("- brz_cust - grade : ", report)
        self.assertIn("오류 2", v.status)          # smallint + 정상 컬럼 없는 테이블
        issues = v.build_issues()
        self.assertIn("오류", list(issues["수준"]))
        self.assertIn("- brz_cust : 정상 컬럼이 하나도 없음", report)
        self.assertNotIn("행 ", report.split("\n", 1)[1])          # 줄에 행 번호 없음
        self.assertEqual([o.name for o in V.outputs], ["report", "issues"])
        self.assertEqual([i.name for i in V.inputs], ["metadata"])

    def test_validation_csv(self):
        import csv as _csv
        import tempfile
        import pandas as pd
        DataFrame = self.mods["langflow.schema"].DataFrame
        df = DataFrame(pd.DataFrame(LogicalDesignHeaderTest.R + rows(
            ["bronze", "brz_cust", "grade", 1, "N", "N", "Y", "smallint", None, None, None], headers=NEW_H)))
        issues = self.ns["Bronze_Validator.py"]["BronzeTypeValidator"](metadata=[df]).build_issues()
        path = os.path.join(ROOT, "langflow_component", "bronze", "Bronze_ValidationCSV.py")
        ns = {"__name__": "lf_csv"}
        with open(path, encoding="utf-8") as fh:
            exec(compile(fh.read(), path, "exec"), ns)
        with tempfile.TemporaryDirectory() as d:
            c = ns["BronzeValidationCSV"](issues=[issues], folder=d, file_name="v.csv", add_timestamp=False)
            msg = c.save().text
            self.assertIn("오류 2건, 경고 1건", msg)
            with open(os.path.join(d, "v.csv"), encoding="utf-8-sig", newline="") as f:
                got = list(_csv.reader(f))
        self.assertEqual(got[0], ["테이블", "컬럼", "오류사유"])
        self.assertEqual(got[1][:2], ["brz_cust", "grade"])
        self.assertIn("smallint", got[1][2])
        self.assertEqual(got[2], ["brz_cust", "", "정상 컬럼이 하나도 없음 → 테이블 제외"])
        self.assertEqual(got[3][:2], ["brz_order", "order_amt"])
        self.assertTrue(got[3][2].startswith("[경고] "))
        self.assertEqual(len(got), 4)                                   # 참고 제외

    def _ddl(self, metadata, **kw):
        D = self.ns["Bronze_DDL.py"]["BronzeIcebergDDL"]
        opt = dict(catalog="iceberg_data", skip_error_tables=True, partition_by_base_dt=True, column_comment=True,
                   if_not_exists=True, file_format="PARQUET", table_properties="", header_mapping="", not_null=False)
        return D(metadata=metadata, **dict(opt, **kw))

    def test_ddl_component(self):
        import pandas as pd
        DataFrame = self.mods["langflow.schema"].DataFrame
        bad = rows(["bronze", "brz_cust", "grade", 1, "N", "N", "Y", "smallint", None, None, None],
                   ["bronze", "brz_dup", "base_dt", 1, "N", "N", "Y", "date", None, None, None],
                   ["bronze", "brz_dup", "id", 2, "N", "N", "Y", "integer", None, None, None],
                   [None, "brz_nosch", "id", 1, "N", "N", "Y", "integer", None, None, None], headers=NEW_H)
        d = self._ddl([DataFrame(pd.DataFrame(LogicalDesignHeaderTest.R + bad))])
        sql = d.build_sql().text
        self.assertEqual(sql.count("CREATE TABLE"), 1)
        self.assertIn("CREATE TABLE IF NOT EXISTS iceberg_data.bronze.brz_order (\n    btch_id varchar,\n    base_dt date,\n"
                      "    ld_dtm timestamp,\n    src_sys_cd varchar,\n    order_id bigint,", sql)
        self.assertIn("    format = 'PARQUET',\n    partitioning = ARRAY['base_dt']\n", sql)
        res = list(d.build_tables()["결과"])
        self.assertEqual(res[0], "생성")
        self.assertIn("smallint", res[1])
        self.assertIn("base_dt: 공통 적재 컬럼과 이름이 같음", res[2])
        self.assertIn("Schema 가 비어 있음", res[3])
        names = [i.name for i in type(d).inputs]
        self.assertNotIn("schema_name", names)
        self.assertNotIn("audit_columns", names)

    def test_partition_option(self):
        import pandas as pd
        df = self.mods["langflow.schema"].DataFrame(pd.DataFrame(LogicalDesignHeaderTest.R))
        self.assertNotIn("partitioning", self._ddl([df], partition_by_base_dt=False).build_sql().text)
        sql = self._ddl([df], table_properties="partitioning=ARRAY['order_id']").build_sql().text
        self.assertEqual(sql.count("partitioning"), 1)
        self.assertIn("ARRAY['order_id']", sql)

    def test_message_input_and_header_error(self):
        Message = self.mods["langflow.schema.message"].Message
        d = self._ddl(Message(text="Schema\t테이블명\t컬럼명\t데이터타입\nbronze\tbrz_a\tid\tbigint"), catalog="")
        self.assertIn("CREATE TABLE IF NOT EXISTS bronze.brz_a (\n    btch_id varchar,", d.build_sql().text)
        d.metadata = Message(text="a,b\n1,2")
        self.assertTrue(d.build_sql().text.startswith("-- 필수 헤더가 없음"))


NEW_H = ["Schema", "Table", "Column", "Sort", "PK_YN", "FK_YN", "Nullable", "DataType", "Length", "Precision", "Scale"]


class LogicalDesignHeaderTest(unittest.TestCase):
    """논리설계서 엑셀 헤더: Schema, Table, Column, Sort, PK_YN, FK_YN, Nullable, DataType, Length, Precision, Scale"""

    R = rows(
        ["bronze", "brz_order", "order_amt", 3, "N", "N", "Y", "decimal", 18, None, 2],
        ["bronze", "brz_order", "order_id", 1, "Y", "N", "N", "bigint", None, None, None],
        ["bronze", "brz_order", "cust_nm", 2, "N", "Y", "Y", "varchar", 100, None, None],
        headers=NEW_H)

    def test_headers_and_sort(self):
        res = validate_rows(self.R)
        self.assertFalse(res.header_error)
        self.assertEqual(res.count(ERROR), 0, levels(res))
        sql = build_ddl(self.R).sql()
        self.assertIn("CREATE TABLE IF NOT EXISTS bronze.brz_order (\n    order_id bigint,\n    cust_nm varchar,\n"
                      "    order_amt decimal(18,2)\n)", sql)
        self.assertIn("-- PK: order_id", sql)
        self.assertNotIn("NOT NULL", sql)                          # 기본은 Nullable 반영 안 함

    def test_length_as_precision(self):
        res = validate_rows(self.R)
        self.assertTrue(any(i.level == WARN and "Length 18 을 Precision" in i.message for i in res.issues))
        self.assertTrue(any(i.level == INFO and "Length 는 DDL 에 쓰지 않음" in i.message for i in res.issues))
        self.assertTrue(any(i.level == INFO and "FK_YN" in i.message for i in res.issues))

    def test_not_null_option(self):
        sql = build_ddl(self.R, DDLOptions(not_null=True)).sql()
        self.assertIn("order_id bigint NOT NULL,", sql)
        self.assertIn("cust_nm varchar,", sql)

    def test_sort_problems(self):
        r = rows(["bronze", "t", "a", 1, "", "", "", "bigint", "", "", ""],
                 ["bronze", "t", "b", "", "", "", "", "bigint", "", "", ""],
                 headers=NEW_H)
        res = validate_rows(r)
        self.assertTrue(any("Sort 가 빈 컬럼" in i.message for i in res.issues))
        self.assertIn("a bigint,\n    b bigint", build_ddl(r).sql())     # 입력 순서
        r2 = rows(["bronze", "t", "a", 2, "", "", "", "bigint", "", "", ""],
                  ["bronze", "t", "b", 2, "", "", "", "bigint", "", "", ""],
                  ["bronze", "t", "c", "x", "", "", "", "bigint", "", "", ""], headers=NEW_H)
        msgs = [i.message for i in validate_rows(r2).issues]
        self.assertTrue(any("Sort 'x' 가 정수가 아님" in m for m in msgs), msgs)

    def test_pk_nullable_and_bad_nullable(self):
        r = rows(["bronze", "t", "id", 1, "Y", "", "Y", "bigint", "", "", ""],
                 ["bronze", "t", "nm", 2, "", "", "?", "varchar", "", "", ""], headers=NEW_H)
        msgs = [i.message for i in validate_rows(r).issues]
        self.assertTrue(any("PK 컬럼인데 Nullable = Y" in m for m in msgs))
        self.assertTrue(any("Nullable '?' 을 알 수 없음" in m for m in msgs))

    def test_clean_rows_keep_sort_and_nullable(self):
        clean = validate_rows(self.R).clean_rows()
        self.assertEqual([c["Column"] for c in clean], ["order_id", "cust_nm", "order_amt"])
        self.assertEqual([c["Nullable"] for c in clean], ["N", "Y", "Y"])
        self.assertIn("order_id bigint NOT NULL", build_ddl(clean, DDLOptions(not_null=True)).sql())


class StandardTypeTest(unittest.TestCase):
    """표준화팀 표준 타입 9개 → Presto Iceberg 타입"""

    STD = [("char", 10, None, None, "varchar"), ("varchar", 100, None, None, "varchar"),
           ("date", None, None, None, "date"), ("integer", None, None, None, "integer"),
           ("decimal", None, 18, 2, "decimal(18,2)"), ("biginteger", None, None, None, "bigint"),
           ("binary", 16, None, None, "varbinary"), ("timestamp", None, None, None, "timestamp"),
           ("time", None, None, None, "time")]

    def test_all_converted(self):
        for case in (str.lower, str.upper):
            r = rows(*[["bronze", "t", "c%d" % i, i, "N", "N", "Y", case(ty), ln, p, s]
                       for i, (ty, ln, p, s, _) in enumerate(self.STD, 1)], headers=NEW_H)
            res = validate_rows(r)
            self.assertEqual((res.count(ERROR), res.count(WARN)), (0, 0), levels(res))
            sql = build_ddl(r).sql()
            for i, x in enumerate(self.STD, 1):
                self.assertRegex(sql, r"(?m)^    c%d %s,?$" % (i, x[4].replace("(", r"\(").replace(")", r"\)")))

    def test_length_in_parentheses(self):
        self.assertEqual(validate_type("char(10)")[0], "varchar")
        self.assertEqual(validate_type("binary(16)")[0], "varbinary")
        self.assertIsNone(validate_type("biginteger(20)")[0])

    def test_non_standard_still_error(self):
        for raw in ("nvarchar2", "datetime", "smallint", "number"):
            self.assertIsNone(validate_type(raw)[0], raw)

    def test_non_standard_converted_with_warning(self):
        for raw, to in (("nvarchar", "varchar"), ("NVARCHAR(100)", "varchar"), ("Duration", "integer")):
            t, msgs = validate_type(raw)
            self.assertEqual((t, [m[0] for m in msgs]), (to, [WARN]), raw)
        r = rows(["bronze", "t", "nm", 1, "N", "N", "Y", "nvarchar", 100, None, None],
                 ["bronze", "t", "run_time", 2, "N", "N", "Y", "Duration", None, None, None], headers=NEW_H)
        self.assertIn("    nm varchar,\n    run_time integer\n)", build_ddl(r).sql())


if __name__ == "__main__":
    unittest.main()
