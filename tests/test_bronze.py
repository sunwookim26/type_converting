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
                          ("numeric(10,2)", "decimal"), ("bool", "boolean"),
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
        self.ok("decimal", "decimal(10,0)", 10, 0)
        self.ok("decimal", "decimal(38,18)", level=INFO)                  # 둘 다 비면 기본값
        self.ok("decimal()", "decimal(38,18)", "", " ", level=INFO)
        self.ok("decimal(10,2)", "decimal(10,2)", 12, 2, level=WARN)     # 데이터타입 값 우선
        self.bad("decimal", None, 2, contains="Precision 이 없음")         # 하나만 비면 오류
        self.bad("decimal", 10, None, contains="Scale 이 없음")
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
        self.assertEqual([i.row_no for i in errs], [5])                             # 테이블명이 없는 행만 오류
        self.assertEqual([(i.row_no, i.message) for i in res.issues if i.level == WARN],
                         [(6, "칼럼명(영문) 없음 (엑셀 6행) → 컬럼 제외"), (7, "데이터 타입 없음 → 컬럼 제외")])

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
        self.assertNotIn("bronze.brz_cust", sql)                   # 오류 테이블 제외
        why = "오류 있음 (grade: 'smallint': Presto Iceberg 타입이 아님 → integer)"
        self.assertEqual(res.skipped, [("bronze.brz_cust", why)])
        self.assertTrue(sql.startswith(f"-- ===== DDL 을 만들지 않은 테이블 1개 =====\n-- brz_cust : {why}\n\nCREATE TABLE"), sql)
        self.assertIn("\n)\nCOMMENT 'PK : 없음'\nWITH (\n    format", sql)      # 컬럼 목록 다음, WITH 앞
        self.assertNotIn("-- PK", sql)

    def test_keep_error_tables(self):
        sql = build_ddl(self.R, DDLOptions(skip_error_tables=False)).sql()
        self.assertIn("-- grade : 'smallint': Presto Iceberg 타입이 아님 → integer (컬럼 제외)\nCREATE", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS brz_cust (\n    cust_id bigint\n)", sql)

    def test_options(self):
        r = rows(["brz_a", "id", "bigint", None, None, "아이디", "Y", "주문's"],
                 headers=H + ["컬럼한글명", "PK", "테이블한글명"])
        sql = build_ddl(r, DDLOptions(schema="bronze", audit_columns=True, if_not_exists=False,
                                      table_properties="format_version=2\npartitioning=ARRAY['id']")).sql()
        self.assertIn("CREATE TABLE bronze.brz_a (", sql)
        self.assertIn("    btch_id varchar,\n    base_dt date,\n    ld_dtm timestamp,\n    src_sys_cd varchar,\n"
                      "    id bigint COMMENT '아이디'\n)", sql)
        self.assertIn(")\nCOMMENT '주문''s / PK : id'\nWITH (", sql)                  # 테이블 설명이 있으면 뒤에 붙임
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
    for n in ["BoolInput", "FileInput", "HandleInput", "IntInput", "MessageTextInput", "MultilineInput", "Output", "DropdownInput"]:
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
        for f in ("Bronze_Validator.py", "02_Bronze_DDL.py"):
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
        self.assertIn("- brz_cust : 정상 컬럼이 하나도 없음 (모든 컬럼이 오류이거나 빈칸)", report)
        self.assertNotIn("행 ", report.split("\n", 1)[1])          # 줄에 행 번호 없음
        self.assertEqual([o.name for o in V.outputs], ["report", "issues"])
        self.assertEqual([i.name for i in V.inputs], ["metadata"])

    def test_validator_same_rules_as_ddl(self):
        """DDL 에서 빠지는 이유가 검증 결과에도 나와야 한다"""
        r = rows(["bronze", "t", "base_dt", 1, "N", "N", "Y", "date", None, None, None],
                 ["bronze", "t", "reg_dtm", 2, "N", "N", "Y", "DATETIME", None, None, None], headers=NEW_H)
        report = self.ns["Bronze_Validator.py"]["BronzeTypeValidator"](metadata=r).build_report().text
        self.assertIn("- t - base_dt : 공통 적재 컬럼과 이름이 같음", report)
        self.assertIn("- t - reg_dtm : 표준 타입 아님: datetime → timestamp 로 변환", report)

    def test_validation_csv(self):
        import csv as _csv
        import tempfile
        import pandas as pd
        DataFrame = self.mods["langflow.schema"].DataFrame
        df = DataFrame(pd.DataFrame(LogicalDesignHeaderTest.R + rows(
            ["bronze", "brz_cust", "grade", 1, "N", "N", "Y", "smallint", None, None, None],
            ["bronze", "brz_order", "reg_dtm", 4, "N", "N", "Y", "datetime", None, None, None], headers=NEW_H)))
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
        self.assertEqual(got[2], ["brz_cust", "", "정상 컬럼이 하나도 없음 (모든 컬럼이 오류이거나 빈칸) → 테이블 제외"])
        self.assertEqual(got[3][:2], ["brz_order", "reg_dtm"])
        self.assertTrue(got[3][2].startswith("[경고] "))
        self.assertEqual(len(got), 4)                                   # 참고 제외

    def _ddl(self, metadata, **kw):
        D = self.ns["02_Bronze_DDL.py"]["BronzeIcebergDDL"]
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
        self.assertIn("제외: 스키마명 없음", res[3])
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
        ["bronze", "brz_order", "order_amt", 3, "N", "N", "Y", "decimal", None, 18, 2],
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
        self.assertIn(")\nCOMMENT 'PK : order_id'\nWITH (", sql)
        self.assertNotIn("NOT NULL", sql)                          # 기본은 Nullable 반영 안 함

    def test_decimal_precision_and_scale(self):
        """decimal: 정밀도·스케일이 둘 다 비면 (38,18), 하나만 비면 오류로 보고 그 컬럼만 제외. Length 는 보지 않음"""
        def d(no, name, typ, length=None, prec=None, scale=None):
            return ["bronze", "t", name, no, "N", "N", "Y", typ, length, prec, scale]
        r = rows(d(1, "id", "integer"), d(2, "def1", "decimal"), d(3, "def2", "DECIMAL", 18, " ", ""), d(4, "def3", "decimal()"),
                 d(5, "a", "decimal", 18, None, 2), d(6, "b", "decimal", None, 18, None), d(7, "c", "decimal", None, None, 0),
                 d(8, "d", "decimal", None, 0, 0), d(9, "e", "decimal", 18, "-", 2), d(10, "f", "decimal", None, 18, "x"),
                 d(11, "ok1", "decimal", None, 18, 2), d(12, "ok2", "decimal", None, 18, 0), d(13, "ok3", "decimal(10,3)"), headers=NEW_H)
        want = [("a", "decimal 정밀도 없음"), ("b", "decimal 스케일 없음"), ("c", "decimal 정밀도 없음"), ("d", "decimal 정밀도가 0"),
                ("e", "decimal 정밀도가 숫자가 아님 (-)"), ("f", "decimal 스케일이 숫자가 아님 (x)")]
        res = validate_rows(r)
        self.assertEqual([(i.level, i.column, i.message) for i in res.issues if i.level != INFO],
                         [(ERROR, c, f"{why} → 컬럼 제외") for c, why in want])
        self.assertEqual([i.column for i in res.issues if "decimal(38,18)" in i.message], ["def1", "def2", "def3"])
        sql = build_ddl(r).sql()                                              # 테이블은 만들어짐
        self.assertIn("".join(f"-- {c} : {why} (컬럼 제외)\n" for c, why in want)
                      + "CREATE TABLE IF NOT EXISTS bronze.t (\n    id integer,\n    def1 decimal(38,18),\n    def2 decimal(38,18),\n"
                      "    def3 decimal(38,18),\n    ok1 decimal(18,2),\n    ok2 decimal(18,0),\n    ok3 decimal(10,3)\n)", sql)
        bad = build_ddl(r + rows(d(14, "z", "smallint"), headers=NEW_H))      # 테이블을 뺀 이유는 z
        self.assertEqual(bad.skipped, [("bronze.t", "오류 있음 (z: 'smallint': Presto Iceberg 타입이 아님 → integer)")])

    def test_length_and_fk_are_info(self):
        res = validate_rows(self.R)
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
        self.assertEqual([i.message for i in res.issues if i.column == "b"], ["속성순번 없음 → 컬럼 제외"])
        self.assertIn("-- b : 속성순번 없음 (컬럼 제외)\nCREATE TABLE IF NOT EXISTS bronze.t (\n    a bigint\n)", build_ddl(r).sql())
        r0 = [dict(x, Sort="") for x in r]                                    # Sort 를 아예 안 쓴 표는 입력 순서로
        self.assertIn("a bigint,\n    b bigint", build_ddl(r0).sql())
        r2 = rows(["bronze", "t", "a", 2, "", "", "", "bigint", "", "", ""],
                  ["bronze", "t", "b", 2, "", "", "", "bigint", "", "", ""],
                  ["bronze", "t", "c", "x", "", "", "", "bigint", "", "", ""], headers=NEW_H)
        msgs = [i.message for i in validate_rows(r2).issues]
        self.assertTrue(any("속성순번이 숫자가 아님 (x)" in m for m in msgs), msgs)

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
        for raw in ("nvarchar2", "smallint", "number"):
            self.assertIsNone(validate_type(raw)[0], raw)

    def test_non_standard_converted_with_warning(self):
        for raw, to in (("nvarchar", "varchar"), ("NVARCHAR(100)", "varchar"), ("Duration", "integer"),
                        ("DATETIME", "timestamp"), (" datetime(6) ", "timestamp"), ("DateTime2", "timestamp"), ("smalldatetime", "timestamp")):
            t, msgs = validate_type(raw)
            self.assertEqual((t, [m[0] for m in msgs]), (to, [WARN]), raw)
        r = rows(["bronze", "t", "nm", 1, "N", "N", "Y", "nvarchar", 100, None, None],
                 ["bronze", "t", "run_time", 2, "N", "N", "Y", "Duration", None, None, None], headers=NEW_H)
        self.assertIn("    nm varchar,\n    run_time integer\n)", build_ddl(r).sql())


COL_H = ["테이블명(한글)", "테이블명(영문)", "속성순번", "칼럼명(한글)", "칼럼명(영문)", "칼럼설명", "PK 여부", "FK 여부",
         "NULL 허용", "데이터 타입", "길이", "정밀도", "스케일"]
TAB_H = ["주제영역(대)", "주제영역(중)", "엔터티명(한글)", "테이블명(영문)", "테이블정의"]
MAP_H = ["테이블명(한글)", "테이블명(영문)", "순번", "칼럼명(한글)", "칼럼명(영문)"] + [f"기타{i}" for i in range(9)] + [
    "원천시스템", "원천스키마", "원천테이블", "원천칼럼(복수 허용)", "변환 설명"]              # O, P, Q, R, S 열


def map_row(table, column, src_table, src_column):
    return ["", table, None, "", column] + [None] * 9 + ["ABC", None, src_table, src_column, "그대로"]


class ExcelReaderTest(unittest.TestCase):
    """설계 엑셀 템플릿(칼럼정의 + 테이블정의 + 매핑정의) → 표 하나 → DDL"""
    COLS = [["주문", "BRZ_ORDER", 2, "금액", "ORDER_AMT", "", "N", "N", "Y", "decimal", None, 18, 2],
            ["주문", "BRZ_ORDER", 1, "번호", "ORDER_ID", "", "Y", "N", "N", "biginteger", None, None, None],
            ["고객", "brz_cust", 1, "이름", "cust_nm", "", "N", "N", "Y", "varchar", 50, None, None]]
    TABS = [["영업 배송", "주문", "주문", "brz_order", "설명"], ["공통 마스터 ", "고객", "고객", "BRZ_CUST ", "설명"]]
    MAPS = [map_row("brz_order", "order_amt", "TB_ORD", "AMT"), map_row("BRZ_ORDER", "ORDER_ID", "TB_ORD", None),
            map_row("brz_cust", "CUST_NM", "TB_CUST", "FIRST_NM\nLAST_NM")]

    def setUp(self):
        try:
            import openpyxl  # noqa: F401
            import pandas  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("openpyxl/pandas 없음")
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.mods = install_fake_langflow()

    def book(self, cols=None, tabs=None, maps=None, col_h=COL_H, tab_h=TAB_H, map_h=MAP_H,
             names=("칼럼정의", "테이블정의", "매핑정의")):
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = "표지"
        for name, head, data in ((names[0], col_h, cols or self.COLS), (names[1], tab_h, tabs or self.TABS),
                                 (names[2], map_h, maps or self.MAPS)):
            ws = wb.create_sheet(name)
            ws.append(head)
            for r in data:
                ws.append(r)
        path = os.path.join(self.dir.name, "design.xlsx")
        wb.save(path)
        return path

    def comp(self, fname, cls, **kw):
        path = os.path.join(ROOT, "langflow_component", "bronze", fname)
        ns = {"__name__": "lf_" + fname[:-3]}
        with open(path, encoding="utf-8") as fh:
            exec(compile(fh.read(), path, "exec"), ns)
        return ns[cls](**kw)

    def ddl(self, path):
        r = self.comp("01_Bronze_ExcelReader.py", "BronzeExcelReader", excel_file=path)
        d = self.comp("02_Bronze_DDL.py", "BronzeIcebergDDL", metadata=[r.build_design()], catalog="my_catalog")
        return d.build_sql().text, r

    def test_excel_to_ddl(self):
        sql, r = self.ddl(self.book())
        self.assertTrue(sql.startswith('CREATE TABLE IF NOT EXISTS my_catalog.sld.brz_order ('), sql)
        self.assertIn("src_sys_cd varchar,\n    order_id bigint COMMENT '원천없음-그대로',\n"                 # 속성순번 순서, R열 빈칸
                      "    order_amt decimal(18,2) COMMENT 'TB_ORD.AMT'\n)\nCOMMENT '주문 / PK : order_id'\nWITH (", sql)
        self.assertIn("\n)\nCOMMENT '고객 / PK : 없음'\nWITH (", sql)
        self.assertIn("cust_nm varchar COMMENT 'TB_CUST.FIRST_NM, LAST_NM'", sql)                          # 여러 줄 칸
        self.assertIn("\n\nCREATE TABLE IF NOT EXISTS my_catalog.mst.brz_cust (", sql)            # 앞뒤 공백은 무시
        self.assertIn("테이블 2개 / 컬럼 3개", r.build_report().text)

    def test_table_korean_name(self):
        """칼럼정의 A열 테이블명(한글) → 테이블 COMMENT 의 PK 앞. 첫 행에만 있거나 없어도 됨"""
        def col(ko, table, no, name, typ="date", pk="N"):
            return [ko, table, no, "", name, "", pk, None, None, typ, None, None, None]
        cols = [col("주문\n마스터's", "t_a", None, "x"), col(None, "T_A", 1, "id", pk="Y"),       # 첫 행의 컬럼이 빠져도 이름은 남음
                col(None, "t_b", 1, "id"), col("이름 1", "t_c", 1, "id"), col("이름 2", "t_c", 2, "nm"),
                col("뒤에 남은 이름", None, None, None, None, None)]                                        # 이름만 있는 행은 빈 행으로 봄
        tabs = [["공통 마스터", "", "", t, ""] for t in ("t_a", "t_b", "t_c")]
        path = self.book(cols, tabs)
        sql, r = self.ddl(path)
        for t, want in (("t_a", "주문 마스터''s / PK : id"), ("t_b", "PK : 없음"), ("t_c", "이름 1 / PK : 없음")):
            self.assertRegex(sql, rf"(?s)mst\.{t} \([^;]*?\n\)\nCOMMENT '{want}'\nWITH")
        self.assertNotIn("테이블명(영문)이 없어", sql)
        self.assertIn("PK 만 들어감 1개: t_b", r.build_report().text)
        v = self.comp("Bronze_Validator.py", "BronzeTypeValidator", metadata=[r.build_design()]).build_issues()
        self.assertEqual([x["내용"] for x in v.to_dict(orient="records") if "한글명" in x["내용"]], ["테이블한글명이 행마다 다름 → 첫 값 사용"])
        sql, r = self.ddl(self.book(col_h=["다른 헤더"] + COL_H[1:]))                                 # 헤더가 없어도 DDL 은 만듦
        self.assertIn("COMMENT 'PK : order_id'", sql)
        self.assertIn("PK 만 들어감 2개", r.build_report().text)

    def test_columns_after_m_are_ignored(self):
        cols = [c + ["X", "bigint", 99] for c in self.COLS]
        sql, _ = self.ddl(self.book(cols, col_h=COL_H + ["테이블명(영문)", "데이터 타입", "스케일"]))
        self.assertIn("order_amt decimal(18,2)", sql)
        with self.assertRaisesRegex(ValueError, "스케일"):                       # N열 이후에만 있으면 없는 것으로 봄
            self.ddl(self.book(cols, col_h=COL_H[:12] + ["다른이름", "스케일", "a", "b"]))

    def test_schema_not_resolved(self):
        cols = self.COLS + [["", n, 1, "", "id", "", "Y", "N", "N", "integer", None, None, None]
                            for n in ("t_none", "t_blank", "t_dup")]
        tabs = self.TABS + [[None, "", "", "t_blank", ""], ["제품 개발", "", "", "t_dup", ""],
                            ["제품 제조", "", "", "t_dup", ""], ["제품 개발", "", "", "t_unused", ""]]
        sql, r = self.ddl(self.book(cols, tabs))
        self.assertEqual(sql.count("CREATE TABLE"), 2)
        self.assertTrue(sql.startswith("-- ===== DDL 을 만들지 않은 테이블 3개 =====\n-- t_none : 맵핑된 스키마명 없음\n"
                                       "-- t_blank : 스키마명 없음\n-- t_dup : 스키마명이 여러 개 (제품 개발 / 제품 제조)\n\nCREATE TABLE"), sql)
        rep = r.build_report().text
        for s in ("맵핑된 스키마명 없음 (테이블정의 시트에 없는 테이블) 1개: t_none", "(주제영역(대)가 빈칸) 1개: t_blank", "t_dup(제품 개발 / 제품 제조)",
                  "컬럼이 없음 1개: t_unused"):
            self.assertIn(s, rep)

    def test_header_and_sheet_name_variants(self):
        h = ["테이블명 (한글)", "테이블명\n(영문)", "속성 순번", "컬럼명(한글)", "컬럼명(영문)", "컬럼설명", "PK여부", "FK여부",
             "Null 허용", "데이터타입", "길이", "정밀도", "스케일"]
        self.assertIn("order_amt decimal(18,2)", self.ddl(self.book(col_h=h, names=("컬럼정의 ", "테이블 정의", "매핑정의")))[0])

    def test_comment_from_mapping(self):
        cols = self.COLS + [["", "brz_cust", n, "", c, "", "N", "N", "Y", "varchar", 10, None, None]
                            for n, c in ((2, "a"), (3, "b"), (4, "c"), (5, "d"))]
        maps = self.MAPS + [map_row("brz_cust", "a", None, "ONLY_COL"), map_row("brz_cust", "b", "T1", "X"),
                            map_row("brz_cust", "b", "T2", "Y'Z"), map_row("brz_cust", "c", None, "  "),
                            map_row("brz_cust", "zz", "T1", "X")]
        maps[-2][18] = "\n코드 변환\n (M→1) "
        sql, r = self.ddl(self.book(cols, maps=maps))
        for s in ("a varchar COMMENT 'ONLY_COL'", "b varchar COMMENT 'T1.X, T2.Y''Z'", "c varchar COMMENT '원천없음-코드 변환 (M→1)'", "d varchar\n)"):
            self.assertIn(s, sql)
        rep = r.build_report().text
        for s in ("COMMENT: 원천테이블.원천칼럼 4개 / 원천없음 2개 / 매핑 없음 1개", "COMMENT 가 비는 컬럼 1개: brz_cust.d",
                  "원천테이블이 비어 있음 1개: brz_cust.a", "칼럼정의에 없는 컬럼 1개: brz_cust.zz"):
            self.assertIn(s, rep)

    def test_no_source_and_no_description(self):
        maps = [r[:18] + [None] if r[4] == "ORDER_ID" else r for r in self.MAPS]
        sql, r = self.ddl(self.book(maps=maps))
        self.assertIn("order_id bigint COMMENT '원천없음',", sql)
        self.assertIn("변환 설명도 비어 있음 1개: BRZ_ORDER.ORDER_ID", r.build_report().text)

    def test_missing_cells_drop_only_that_column(self):
        def col(no, name, typ, pk="N", prec=None, table="t_a", scale=None):
            return ["", table, no, "", name, "", pk, None, None, typ, None, prec, scale]
        cols = [col(1, "ID", "integer", "Y"), col(None, "KEY2", "integer", "Y"), col(3, "no_type", None),
                col(None, "both", None), col(4, "amt", "decimal", scale=2), col(5, None, "date"), col("a", "bad_no", "date"),
                col(6, "ok_amt", "decimal"), col(7, None, "date", table="t_noname"),
                col(None, "x", "date", table="t_nosort"), col(8, "lost", "date", table=None)]
        tabs = [["공통 마스터", "", "", t, ""] for t in ("t_a", "t_noname", "t_nosort")]
        sql, _ = self.ddl(self.book(cols, tabs))
        self.assertEqual(sql.split("CREATE TABLE")[0], "\n".join([
            "-- ===== DDL 을 만들지 않은 테이블 2개 =====",
            "-- t_nosort : 만들 수 있는 컬럼이 없음 (속성순번 없음)",
            "-- t_noname : 만들 수 있는 컬럼이 없음 (칼럼명(영문) 없음)",
            "-- ===== 테이블명(영문)이 없어 읽지 못한 행 1개 =====",
            "-- 엑셀 12행 : 테이블명(영문) 없음 (컬럼 lost)", "",
            "-- key2 : 속성순번 없음 (컬럼 제외)",
            "-- no_type : 데이터 타입 없음 (컬럼 제외)",
            "-- both : 속성순번 없음, 데이터 타입 없음 (컬럼 제외)",
            "-- amt : decimal 정밀도 없음 (컬럼 제외)",
            "-- bad_no : 속성순번이 숫자가 아님 (a) (컬럼 제외)",
            "-- 엑셀 7행 : 칼럼명(영문) 없음 (컬럼 제외)", ""]))
        self.assertIn("src_sys_cd varchar,\n    id integer,\n    ok_amt decimal(38,18)\n)\nCOMMENT 'PK : id, key2(제외됨)'\nWITH (", sql)
        self.assertEqual(sql.count("CREATE TABLE"), 1)

    def test_subject_to_schema(self):
        """주제영역(대) 8개 → 스키마. 띄어쓰기까지 같아야 함"""
        want = {"공통 마스터": "mst", "제품 개발": "dev", "제품 제조": "mfg", "품질 관리": "qms",
                "자산 관리": "asst", "자재 관리": "mat", "영업 배송": "sld", "재무 회계": "fin"}
        bad = ["공통마스터", "품질  관리", "영업", "영업/배송", "qms", "Sales Order", "재무\n회계", "제품 개발1"]
        names = {f"t_{i}": s for i, s in enumerate(list(want) + bad)}
        cols = [["", t, "001", "", "id", "", "Y", "N", "N", "integer", None, None, None] for t in names]
        path = self.book(cols, [[s, "", "", t, ""] for t, s in names.items()])
        sql, r = self.ddl(path)
        self.assertEqual(sql.count("CREATE TABLE"), 8)
        for t, s in list(names.items())[:8]:
            self.assertIn(f"\n\nCREATE TABLE IF NOT EXISTS my_catalog.{want[s]}.{t} (\n", sql)
        self.assertTrue(sql.startswith("-- ===== DDL 을 만들지 않은 테이블 8개 =====\n" + "".join(
            f"-- t_{i} : 존재하지 않는 주제영역\n" for i in range(8, 16)) + "\n"), sql)
        self.assertNotIn("***스키마명", sql)
        rep = r.build_report().text
        for s in ("존재하지 않는 주제영역 (띄어쓰기까지 같아야 함) 8개: t_8(공통마스터)", "t_14(재무\\n회계)", "쓸 수 있는 주제영역: 공통 마스터, 제품 개발"):
            self.assertIn(s, rep)
        v = self.comp("Bronze_Validator.py", "BronzeTypeValidator", metadata=[r.build_design()]).build_issues()
        got = [x["내용"] for x in v.to_dict(orient="records") if x["수준"] == ERROR]
        self.assertEqual(got, ["존재하지 않는 주제영역 → 테이블 제외"] * 8)

    def test_schema_with_odd_characters(self):
        """스키마를 직접 넣은 표: 공백/특수문자 스키마도 빼지 않고 따옴표로 감싸 만들고 주석으로 알림"""
        names = {"t_a": " Sales Order ", "t_b": "S&OP", "t_c": "Sales\nOrder", "t_d": "1st", "t_e": "order", "t_f": "영업 (국내)", "t_g": "sales"}
        sql = build_ddl([{"Schema": s, "Table": t, "Column": "id", "DataType": "integer", "PK_YN": "Y"} for t, s in names.items()],
                        DDLOptions(catalog="my_catalog", require_schema=True)).sql()
        self.assertEqual(sql.count("CREATE TABLE"), len(names))
        for t, note, full in (("t_a", "공백/특수문자 수정 필요!!", '"sales order"'), ("t_b", "공백/특수문자 수정 필요!!", '"s&op"'),
                              ("t_c", "공백/특수문자 수정 필요!!", '"sales order"'), ("t_d", "수정 필요 (숫자로 시작)!!", '"1st"'),
                              ("t_e", "수정 필요 (Presto 예약어)!!", '"order"'), ("t_f", "영문 선언 필요!!", '"영업 (국내)"')):
            self.assertIn(f"-- ***스키마명 {note}\nCREATE TABLE IF NOT EXISTS my_catalog.{full}.{t} (\n", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS my_catalog.sales.t_g (", sql)

    def test_table_name_error_reason(self):
        rows_ = [{"Schema": "s", "Table": "주문 표", "Column": "id", "DataType": "integer"}]
        why = "테이블명 '주문 표' 에 한글/전각 문자 → 영문·숫자·_ 만"
        self.assertEqual(build_ddl(rows_).skipped, [("s.주문 표", why)])
        self.assertEqual([i.message for i in validate_rows(rows_).issues if i.level == ERROR], [why])

    def test_sort_number_formats(self):
        cols = [["", "t_a", n, "", c, "", "N", "N", "Y", "date", None, None, None]
                for n, c in (("010", "j"), ("002", "b"), ("001", "a"), (3.0, "c"), ("3번", "x"))]
        sql, _ = self.ddl(self.book(cols, [["공통 마스터", "", "", "t_a", ""]]))
        self.assertIn("src_sys_cd varchar,\n    a date,\n    b date,\n    c date,\n    j date\n)", sql)
        self.assertIn("-- x : 속성순번이 숫자가 아님 (3번) (컬럼 제외)", sql)

    def test_merged_and_centered_cells(self):
        """'병합하고 가운데 맞춤' 한 칸은 병합된 모든 행에 같은 값"""
        import openpyxl
        from openpyxl.styles import Alignment
        cols = [["", t, n, "", c, "", "N", "N", "Y", "date", None, None, None]
                for t in ("t_a", "t_b", "t_c") for n, c in ((1, "x"), (2, "y"))]
        path = self.book(cols, [["영업 배송", "", "", "t_a", ""], [None, "", "", "t_b", ""], [None, "", "", "t_c", ""]])
        wb = openpyxl.load_workbook(path)
        t, c = wb["테이블정의"], wb["칼럼정의"]
        t.merge_cells("A2:A3")                                                  # t_a, t_b 만 병합. t_c 는 빈칸
        t["A2"].alignment = Alignment(horizontal="center", vertical="center")
        for r in (2, 4, 6):
            c.merge_cells(f"B{r}:B{r + 1}")
        wb.save(path)
        sql, _ = self.ddl(path)
        self.assertTrue(sql.startswith("-- ===== DDL 을 만들지 않은 테이블 1개 =====\n-- t_c : 스키마명 없음\n\n"), sql)
        for name in ("t_a", "t_b"):
            self.assertIn(f'my_catalog.sld.{name} (\n    btch_id varchar,\n    base_dt date,\n    ld_dtm timestamp,\n'
                          "    src_sys_cd varchar,\n    x date,\n    y date\n)", sql)

    def test_exception_list(self):
        """99_check_column_exception: DDL 주석 → 제외 목록 텍스트"""
        def col(table, no, name, typ, prec=None):
            return ["", table, no, "", name, "", "N", None, None, typ, None, prec, None]
        cols = [col("t_a", 1, "id", "integer"), col("t_a", None, "rmk", "date"), col("t_a", None, "both", None),
                col("t_a", 3, "amt", "decimal", 18), col("t_a", 4, None, "date"), col("T_B", 1, "ok", "date"),
                col("T_B", 2, "stat", None), col("t_c", 1, "ok", "date"), col("pur_po", 1, "id", "integer"),
                col("loc_rltn", 1, "id", "integer"), col("t_bad", 1, "x", "smallint"), col(None, 1, "lost", "date")]
        tabs = [["영업 배송", "", "", "t_a", ""], ["공통 마스터", "", "", "t_b", ""], ["공통 마스터", "", "", "t_c", ""],
                [None, "", "", "pur_po", ""], ["공통 마스터", "", "", "t_bad", ""]]
        sql, _ = self.ddl(self.book(cols, tabs))
        Message = self.mods["langflow.schema.message"].Message
        for value in (sql, Message(text=sql)):
            got = self.comp("99_check_column_exception.py", "CheckColumnException", ddl=value).build_exceptions().text
            self.assertEqual(got.split("\n"), [
                "DDL 제외 목록: 컬럼 5개 / 테이블 4개", "",
                "[컬럼 제외] 5개  (테이블명 - 컬럼명 : 이유)",
                "t_a - rmk : 속성순번 없음", "t_a - both : 속성순번 없음, 데이터 타입 없음", "t_a - amt : decimal 스케일 없음",
                "t_a - 엑셀 6행 : 칼럼명(영문) 없음", "t_b - stat : 데이터 타입 없음", "",
                "[테이블 제외] 4개  (테이블명 : 이유)",
                "pur_po : 스키마명 없음", "loc_rltn : 맵핑된 스키마명 없음",
                "t_bad : 만들 수 있는 컬럼이 없음 (x: 'smallint': Presto Iceberg 타입이 아님 → integer)",
                "엑셀 13행 : 테이블명(영문) 없음 (컬럼 lost)"])

    def test_exception_list_empty(self):
        sql, _ = self.ddl(self.book())
        got = self.comp("99_check_column_exception.py", "CheckColumnException", ddl=sql).build_exceptions().text
        self.assertEqual(got.count("\n없음"), 2)
        for bad in ("", None, "-- 필수 헤더가 없음"):
            with self.assertRaisesRegex(ValueError, "DDL 이 없습니다"):
                self.comp("99_check_column_exception.py", "CheckColumnException", ddl=bad).build_exceptions()

    def test_comment_lines_stay_in_comment(self):
        cols = [["", "t_a", 1, "", "id", "", "Y", "N", "N", "integer", None, None, None],
                ["", "t_a", "1\nDROP TABLE x;", "", "bad", "", "N", "N", "N", "date", None, None, None]]
        sql, _ = self.ddl(self.book(cols, [["공통 마스터", "", "", "t_a", ""]]))
        self.assertIn("-- bad : 속성순번이 숫자가 아님 (1 DROP TABLE x;) (컬럼 제외)\nCREATE", sql)

    def test_mapping_header_by_position(self):
        h = list(MAP_H)
        h[1], h[17] = "Bronze 테이블 영문명", "원천칼럼"
        sql, r = self.ddl(self.book(map_h=h))
        self.assertIn("COMMENT 'TB_ORD.AMT'", sql)
        self.assertIn("B열 헤더가 'Bronze 테이블 영문명' 라서", r.build_report().text)
        self.assertIn("R열 헤더가 '원천칼럼'", r.build_report().text)
        h[17] = None
        with self.assertRaisesRegex(ValueError, "'매핑정의' 시트 1행에 헤더가 없습니다: 원천칼럼"):
            self.ddl(self.book(map_h=h))
        moved = [[None] + m for m in self.MAPS]                                  # 열이 하나 밀려도 이름으로 찾음
        sql, r = self.ddl(self.book(maps=moved, map_h=["추가"] + MAP_H[:18]))
        self.assertIn("COMMENT 'TB_ORD.AMT'", sql)
        self.assertIn("'원천테이블' 를 Q열이 아니라 R열에서 읽음", r.build_report().text)

    def test_errors_stop(self):
        bad = os.path.join(self.dir.name, "drm.xlsx")
        with open(bad, "wb") as f:
            f.write(b"not a zip")
        for path, msg in ((self.book(names=("칼럼정의", "다른시트", "매핑정의")), "'테이블정의' 시트가 없습니다"), (bad, "DRM"),
                          (os.path.join(self.dir.name, "none.xlsx"), "찾을 수 없습니다"), ("", "올려 주세요")):
            with self.assertRaisesRegex(ValueError, msg):
                self.comp("01_Bronze_ExcelReader.py", "BronzeExcelReader", excel_file=path).build_design()

    def test_hangul_schema_is_warning_once(self):
        rows_ = [{"Schema": "영업", "Table": t, "Column": "id", "DataType": "integer"} for t in ("a", "b")]
        res = validate_rows(rows_, require_schema=True)
        self.assertEqual(res.count(ERROR), 0)
        self.assertEqual([i.message for i in res.issues if i.level == WARN], ["스키마명 '영업' 에 한글이 있음 → 영문 선언 필요 (테이블 2개)"])


if __name__ == "__main__":
    unittest.main()
