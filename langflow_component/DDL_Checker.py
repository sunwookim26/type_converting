"""Iceberg DDL 점검  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣는다.
연결  : 변환 컴포넌트(DDL_*.py)의 'Iceberg DDL' 출력 → 이 컴포넌트의 'Iceberg DDL' 입력
출력  : 점검 결과(텍스트), 점검 표(표), DDL(텍스트, 옵션에 따라 오류 테이블 제외)

수정은 ddlconv/checker.py, langflow_component/checker_template.py 에서 하고
`python tools/build_langflow_component.py` 로 다시 생성한다.
"""
from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message


# 변환기(ddlconv/core.py)와 같은 값 — 생성 시 자동으로 넣음
PRESTO_RESERVED = {'ALTER', 'AND', 'AS', 'BETWEEN', 'BY', 'CASE', 'CAST', 'CONSTRAINT', 'CREATE', 'CROSS', 'CUBE', 'CURRENT_DATE', 'CURRENT_TIME', 'CURRENT_TIMESTAMP', 'CURRENT_USER', 'DEALLOCATE', 'DELETE', 'DESCRIBE', 'DISTINCT', 'DROP', 'ELSE', 'END', 'ESCAPE', 'EXCEPT', 'EXECUTE', 'EXISTS', 'EXTRACT', 'FALSE', 'FOR', 'FROM', 'FULL', 'GROUP', 'GROUPING', 'HAVING', 'IN', 'INNER', 'INSERT', 'INTERSECT', 'INTO', 'IS', 'JOIN', 'LEFT', 'LIKE', 'LOCALTIME', 'LOCALTIMESTAMP', 'NATURAL', 'NORMALIZE', 'NOT', 'NULL', 'ON', 'OR', 'ORDER', 'OUTER', 'PREPARE', 'RECURSIVE', 'RIGHT', 'ROLLUP', 'SELECT', 'TABLE', 'THEN', 'TRUE', 'UESCAPE', 'UNION', 'UNNEST', 'USING', 'VALUES', 'WHEN', 'WHERE', 'WITH'}
AUDIT_COLUMNS = [('btch_id', 'varchar', 'string'), ('base_dt', 'date', 'date'), ('ld_dtm', 'timestamp(6)', 'timestamp_ntz'), ('src_sys_cd', 'varchar', 'string')]

# ===================================================================================
# ddlconv checker: Iceberg(Presto) DDL 텍스트 점검
#
# - 표준 라이브러리만 사용 (Langflow 커스텀 컴포넌트에 그대로 붙여 넣을 수 있게)
# - 변환 컴포넌트가 만든 DDL 뿐 아니라 손으로 고친 DDL 도 점검할 수 있게 직접 파싱한다
# - 수준: 오류(실행하면 실패하거나 데이터가 섞임) / 경고(확인 필요) / 참고
# ===================================================================================
import re
from collections import OrderedDict

ERROR, WARN, INFO = "오류", "경고", "참고"

# 이 파일만 따로 쓸 때를 위한 기본값 (core.py 와 함께 들어가면 core 의 값으로 덮인다)
try:
    PRESTO_RESERVED  # noqa: B018
except NameError:
    PRESTO_RESERVED = {
        "ALTER", "AND", "AS", "BETWEEN", "BY", "CASE", "CAST", "CONSTRAINT", "CREATE", "CROSS", "CUBE",
        "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "CURRENT_USER", "DEALLOCATE", "DELETE",
        "DESCRIBE", "DISTINCT", "DROP", "ELSE", "END", "ESCAPE", "EXCEPT", "EXECUTE", "EXISTS", "EXTRACT",
        "FALSE", "FOR", "FROM", "FULL", "GROUP", "GROUPING", "HAVING", "IN", "INNER", "INSERT", "INTERSECT",
        "INTO", "IS", "JOIN", "LEFT", "LIKE", "LOCALTIME", "LOCALTIMESTAMP", "NATURAL", "NORMALIZE", "NOT",
        "NULL", "ON", "OR", "ORDER", "OUTER", "PREPARE", "RECURSIVE", "RIGHT", "ROLLUP", "SELECT", "TABLE",
        "THEN", "TRUE", "UESCAPE", "UNION", "UNNEST", "USING", "VALUES", "WHEN", "WHERE", "WITH",
    }
try:
    AUDIT_COLUMNS  # noqa: B018
except NameError:
    AUDIT_COLUMNS = [("btch_id", "varchar", "string"), ("base_dt", "date", "date"),
                     ("ld_dtm", "timestamp(6)", "timestamp_ntz"), ("src_sys_cd", "varchar", "string")]

_SIMPLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class CheckIssue:
    def __init__(self, level, table, column, message):
        self.level, self.table, self.column, self.message = level, table, column, message

    def as_dict(self):
        return OrderedDict([("수준", self.level), ("테이블", self.table), ("컬럼", self.column),
                            ("내용", self.message)])


class ColumnDef:
    def __init__(self, name, quoted, type_text):
        self.name, self.quoted, self.type_text = name, quoted, type_text

    @property
    def key(self):
        return self.name if self.quoted else self.name.lower()


class TableDef:
    def __init__(self, raw, name_parts, columns, has_with, if_not_exists):
        self.raw = raw                    # 원문 (앞 주석 포함, 끝 ';' 제외)
        self.name_parts = name_parts      # [(이름, 따옴표 여부)]
        self.columns = columns
        self.has_with = has_with
        self.if_not_exists = if_not_exists

    @property
    def display(self):
        return ".".join(n for n, _ in self.name_parts)

    @property
    def key(self):
        return ".".join(n if q else n.lower() for n, q in self.name_parts)


# -----------------------------------------------------------------------------------
# 파싱
# -----------------------------------------------------------------------------------
def split_statements(text):
    """';' 로 문장을 나눈다 (따옴표 안의 ';' 와 '--' 주석은 무시)."""
    out, buf, i, n = [], [], 0, len(text)
    in_s = in_d = False
    while i < n:
        c = text[i]
        if not in_s and not in_d and c == "-" and text[i:i + 2] == "--":
            j = text.find("\n", i)
            j = n if j < 0 else j
            buf.append(text[i:j])
            i = j
            continue
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        if c == ";" and not in_s and not in_d:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(c)
        i += 1
    tail = "".join(buf)
    if strip_comments(tail).strip():
        out.append(tail)
    return [s for s in out if strip_comments(s).strip()]


def strip_comments(s):
    return "\n".join(ln for ln in s.splitlines() if not ln.strip().startswith("--"))


def split_top(s, sep=","):
    """괄호/따옴표 바깥의 구분자로만 나눈다."""
    parts, buf, depth = [], [], 0
    in_s = in_d = False
    for c in s:
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        elif not in_s and not in_d:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif c == sep and depth == 0:
                parts.append("".join(buf))
                buf = []
                continue
        buf.append(c)
    parts.append("".join(buf))
    return parts


def read_ident(s, i):
    """s[i:] 에서 식별자 하나를 읽는다 → (이름, 따옴표 여부, 다음 위치)."""
    while i < len(s) and s[i].isspace():
        i += 1
    if i < len(s) and s[i] in '"`':
        q = s[i]
        j, name = i + 1, []
        while j < len(s):
            if s[j] == q:
                if j + 1 < len(s) and s[j + 1] == q:
                    name.append(q)
                    j += 2
                    continue
                return "".join(name), True, j + 1
            name.append(s[j])
            j += 1
        raise ValueError("닫히지 않은 따옴표")
    m = re.compile(r"[^\s.(),;\"]+").match(s, i)
    if not m:
        raise ValueError("이름을 읽을 수 없음")
    return m.group(), False, m.end()


def parse_create(stmt):
    body = strip_comments(stmt).strip()
    m = re.match(r"(?is)CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?", body)
    if not m:
        return None
    i = m.end()
    parts = []
    while True:
        name, quoted, i = read_ident(body, i)
        parts.append((name, quoted))
        if i < len(body) and body[i] == ".":
            i += 1
            continue
        break
    rest = body[i:].lstrip()
    if not rest.startswith("("):
        raise ValueError("컬럼 목록 '(' 를 찾을 수 없음")
    depth, end = 0, None
    for k, c in enumerate(rest):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                end = k
                break
    if end is None:
        raise ValueError("괄호가 닫히지 않음")
    cols = []
    for piece in split_top(rest[1:end]):
        piece = piece.strip()
        if not piece:
            continue
        if re.match(r"(?i)^(CONSTRAINT|PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY)\b", piece):
            cols.append(ColumnDef(piece, False, "__CONSTRAINT__"))
            continue
        name, quoted, j = read_ident(piece, 0)
        type_text = re.split(r"(?i)\s+(COMMENT|NOT\s+NULL|NULL|WITH)\b", piece[j:].strip())[0].strip()
        cols.append(ColumnDef(name, quoted, type_text))
    after = rest[end + 1:]
    return TableDef(stmt.strip(), parts, cols, bool(re.match(r"(?is)\s*WITH\s*\(", after)), bool(m.group(1)))


# -----------------------------------------------------------------------------------
# 점검
# -----------------------------------------------------------------------------------
_TYPE_OK = re.compile(r"(?i)^(boolean|integer|int|bigint|real|double|varchar|varbinary|date|time|uuid|"
                      r"timestamp|timestamp with time zone)$")


def check_type(t):
    """→ (수준, 메시지) 또는 None"""
    tt = re.sub(r"\s+", " ", t.strip()).lower()
    if not tt:
        return ERROR, "타입이 비어 있음"
    if tt == "__constraint__":
        return ERROR, "Iceberg(Presto) 는 PRIMARY KEY 등 제약 조건을 지원하지 않음"
    if _TYPE_OK.match(tt):
        if tt == "time":
            return INFO, "time: Presto 버전에 따라 Iceberg 미지원일 수 있음"
        if tt == "timestamp with time zone":
            return INFO, "timestamp with time zone: Presto 엔진에 따라 미지원일 수 있음"
        return None
    m = re.match(r"^timestamp\s*\((\d+)\)(\s+with time zone)?$", tt)
    if m:
        if int(m.group(1)) != 6:
            return ERROR, f"{tt}: Iceberg timestamp 는 마이크로초(6) 기준"
        return WARN, f"{tt}: Presto 버전에 따라 정밀도 표기를 받지 않을 수 있음 (오류 나면 timestamp)"
    m = re.match(r"^decimal\s*\(\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)$", tt)
    if m:
        p, s = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= p <= 38:
            return ERROR, f"{tt}: precision 은 1~38"
        if s > p:
            return ERROR, f"{tt}: scale 이 precision 보다 큼"
        return None
    if tt == "decimal":
        return WARN, "decimal: 자릿수 없음 → Presto 기본값 사용, 자릿수 지정 권장"
    if re.match(r"^varchar\s*\(\s*\d+\s*\)$", tt):
        return WARN, f"{tt}: Iceberg 문자열은 길이 제약이 없음, varchar 로 쓰는 것을 권장"
    if re.match(r"^(char|tinyint|smallint)\b", tt):
        return ERROR, f"{tt}: Iceberg 에 없는 타입 (문자는 varchar, 정수는 integer)"
    if re.match(r"^(array|map|row)\s*\(", tt):
        return INFO, f"{tt}: 복합 타입"
    return ERROR, f"{tt}: Presto Iceberg 에서 인식하지 않는 타입"


def check_ddl(text, check_audit=True):
    """DDL 텍스트 점검 → (TableDef 목록, Issue 목록)"""
    issues, tables = [], []
    stmts = split_statements(text or "")
    if not stmts:
        return [], [CheckIssue(ERROR, "", "", "DDL 이 비어 있음")]
    for stmt in stmts:
        head = " ".join(strip_comments(stmt).split())[:60]
        try:
            t = parse_create(stmt)
        except ValueError as e:
            issues.append(CheckIssue(ERROR, head, "", f"구문 해석 실패: {e}"))
            continue
        if t is None:
            issues.append(CheckIssue(INFO, head, "", "CREATE TABLE 문이 아니라 점검하지 않음"))
            continue
        tables.append(t)

    seen_tables = {}
    audit_names = {n.lower() for n, _, _ in AUDIT_COLUMNS}
    audit_type_noted = set()
    for t in tables:
        name = t.display
        # 테이블 이름
        if t.key in seen_tables:
            issues.append(CheckIssue(ERROR, name, "", f"같은 이름의 테이블이 이미 있음 ('{seen_tables[t.key]}') "
                                                  "→ IF NOT EXISTS 로 무시되거나 데이터가 섞임"))
        else:
            seen_tables[t.key] = name
        if len(t.name_parts) == 1:
            issues.append(CheckIssue(INFO, name, "", "카탈로그·스키마 없이 테이블 이름만 있음 → 실행 위치의 기본값 사용"))
        elif len(t.name_parts) == 2:
            issues.append(CheckIssue(INFO, name, "", "카탈로그 없이 스키마.테이블만 있음 → 실행 위치의 기본 카탈로그 사용"))
        for part, quoted in t.name_parts:
            issues.extend(_ident_issues(name, "", part, quoted, "테이블"))
        if not t.if_not_exists:
            issues.append(CheckIssue(INFO, name, "", "IF NOT EXISTS 없음 → 테이블이 이미 있으면 오류"))
        if not t.has_with:
            issues.append(CheckIssue(INFO, name, "", "WITH (format = ...) 없음 → 기본 포맷 사용"))

        # 컬럼
        real_cols = [c for c in t.columns if c.type_text != "__CONSTRAINT__"]
        if not real_cols:
            issues.append(CheckIssue(ERROR, name, "", "컬럼이 하나도 없음"))
        seen_cols = {}
        for c in t.columns:
            if c.type_text == "__CONSTRAINT__":
                issues.append(CheckIssue(ERROR, name, "", "Iceberg(Presto) 는 PRIMARY KEY 등 제약 조건을 지원하지 않음"))
                continue
            if c.key in seen_cols:
                issues.append(CheckIssue(ERROR, name, c.name, f"컬럼 이름 중복 ('{seen_cols[c.key]}' 와 같음)"))
            else:
                seen_cols[c.key] = c.name
            issues.extend(_ident_issues(name, c.name, c.name, c.quoted, "컬럼"))
            r = check_type(c.type_text)
            if r:
                if check_audit and c.key in audit_names and r[0] != ERROR:
                    # 공통 적재 컬럼의 같은 안내는 테이블마다 반복하지 않고 한 번만
                    if (c.key, r[1]) not in audit_type_noted:
                        audit_type_noted.add((c.key, r[1]))
                        issues.append(CheckIssue(r[0], "(모든 테이블)", c.name, r[1]))
                else:
                    issues.append(CheckIssue(r[0], name, c.name, r[1]))

        # 공통 적재 컬럼 (맨 뒤 4개)
        if check_audit and real_cols:
            want = [(n.lower(), ty.lower()) for n, ty, _ in AUDIT_COLUMNS]
            got = [(c.key, re.sub(r"\s+", " ", c.type_text.lower())) for c in real_cols[-len(want):]]
            if got != want:
                names = {c.key for c in real_cols}
                missing = [n for n, _ in want if n not in names]
                if missing:
                    issues.append(CheckIssue(WARN, name, "", "공통 적재 컬럼 없음: " + ", ".join(missing)))
                else:
                    issues.append(CheckIssue(WARN, name, "", "공통 적재 컬럼이 맨 뒤에 순서대로 있지 않거나 타입이 다름"))
    return tables, issues


def _ident_issues(table, column, ident, quoted, kind):
    out = []
    if not quoted:
        if not _SIMPLE.match(ident):
            out.append(CheckIssue(ERROR, table, column, f"{kind} 이름 '{ident}' 에 특수문자가 있는데 따옴표가 없음"))
        elif ident.upper() in PRESTO_RESERVED:
            out.append(CheckIssue(ERROR, table, column, f"{kind} 이름 '{ident}' 는 Presto 예약어 → 따옴표 필요"))
    elif not _SIMPLE.match(ident):
        out.append(CheckIssue(INFO, table, column, f"{kind} 이름 '{ident}' 에 한글/공백/특수문자 → 뒤쪽 도구 호환성 확인"))
    return out


class CheckResult:
    def __init__(self, tables, issues):
        self.tables, self.issues = tables, issues

    def count(self, level):
        return sum(1 for i in self.issues if i.level == level)

    @property
    def error_tables(self):
        return {i.table for i in self.issues if i.level == ERROR}

    def summary(self):
        ncols = sum(len([c for c in t.columns if c.type_text != "__CONSTRAINT__"]) for t in self.tables)
        return (f"테이블 {len(self.tables)}개 / 컬럼 {ncols}개 점검 · "
                f"오류 {self.count(ERROR)} · 경고 {self.count(WARN)} · 참고 {self.count(INFO)}")

    def report_text(self, show_info=True):
        lines = [("✅ " if not self.count(ERROR) else "❌ ") + self.summary()]
        for level in (ERROR, WARN, INFO):
            items = [i for i in self.issues if i.level == level]
            if not items or (level == INFO and not show_info):
                continue
            lines.append("")
            lines.append(f"[{level}] {len(items)}건")
            for i in items:
                where = i.table + (f".{i.column}" if i.column else "")
                lines.append(f"- {where}: {i.message}" if where else f"- {i.message}")
        return "\n".join(lines)

    def rows(self):
        return [i.as_dict() for i in self.issues]

    def ddl(self, drop_error_tables=False):
        keep = [t for t in self.tables if not (drop_error_tables and t.display in self.error_tables)]
        return "\n\n".join(t.raw.rstrip().rstrip(";") + ";" for t in keep) + ("\n" if keep else "")


def check(text, check_audit=True):
    return CheckResult(*check_ddl(text, check_audit))

def collect_text(items) -> str:
    """Message / Data / 문자열 (단일 또는 리스트) → DDL 텍스트."""
    if items is None:
        return ""
    if not isinstance(items, (list, tuple)):
        items = [items]
    out = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, str):
            out.append(item)
            continue
        text = getattr(item, "text", None)
        if text is None:
            data = getattr(item, "data", None)
            if isinstance(data, dict):
                text = data.get("text") or data.get("content")
        if text:
            out.append(str(text))
    return "\n".join(out)


class IcebergDDLChecker(Component):
    display_name = "Iceberg DDL 점검"
    description = ("Iceberg(Presto) DDL 텍스트를 점검한다: 테이블/컬럼 이름 중복, Iceberg 미지원 타입, "
                   "decimal 자릿수, 예약어·특수문자 이름, 공통 적재 컬럼, 구문 오류.")
    icon = "shield-check"
    name = "IcebergDDLChecker"

    inputs = [
        HandleInput(
            name="ddl",
            display_name="Iceberg DDL",
            input_types=["Message", "Data"],
            is_list=True,
            required=True,
            info="변환 컴포넌트의 'Iceberg DDL' 출력을 연결 (여러 개 연결 가능)",
        ),
        BoolInput(name="check_audit", display_name="공통 적재 컬럼 확인", value=True,
                  info="맨 뒤에 btch_id, base_dt, ld_dtm, src_sys_cd 가 순서대로 있는지"),
        BoolInput(name="show_info", display_name="참고 항목도 표시", value=True, advanced=True),
        BoolInput(name="drop_error_tables", display_name="오류 있는 테이블은 DDL 출력에서 제외", value=False,
                  advanced=True, info="켜면 'DDL' 출력에 오류가 없는 테이블만 남김"),
    ]

    outputs = [
        Output(display_name="점검 결과", name="check_report", method="build_report"),
        Output(display_name="점검 표", name="check_table", method="build_table"),
        Output(display_name="DDL", name="checked_ddl", method="build_ddl"),
    ]

    def _check(self):
        result = check(collect_text(self.ddl), check_audit=bool(self.check_audit))
        self.status = result.summary()
        return result

    def build_report(self) -> Message:
        return Message(text=self._check().report_text(show_info=bool(getattr(self, "show_info", True))))

    def build_table(self) -> DataFrame:
        rows = self._check().rows()
        return DataFrame(rows if rows else [{"수준": "", "테이블": "", "컬럼": "", "내용": "문제 없음"}])

    def build_ddl(self) -> Message:
        return Message(text=self._check().ddl(drop_error_tables=bool(getattr(self, "drop_error_tables", False))))
