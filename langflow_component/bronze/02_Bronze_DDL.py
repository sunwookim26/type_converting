"""Bronze Iceberg DDL  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고
        Check & Save.
연결  : 'Bronze 설계 엑셀 읽기' 의 설계 데이터 → 이 컴포넌트의 '설계 데이터' → DDL 출력을 'DDL 파일 저장'(DDL_SaveToSql.py)의 '저장할 텍스트'로
출력  : DDL(텍스트), 생성 결과(표)

수정은 bronzeddl/core.py, langflow_component/bronze/*_template.py 에서 하고
`python tools/build_bronze_component.py` 로 다시 생성.
"""
from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, MessageTextInput, MultilineInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message


# ===================================================================================
# bronzeddl core: Bronze 설계 엑셀(Presto 타입) 검증 + Iceberg(Presto) DDL 생성
#
# - 표준 라이브러리만 사용 (Langflow 커스텀 컴포넌트에 그대로 붙여 넣을 수 있게)
# - 입력: 행(dict) 목록. 1행 헤더 = Schema, Table, Column, Sort, PK_YN, FK_YN, Nullable, DataType,
#         Length, Precision, Scale (필수: Table, Column, DataType / 나머지 선택, 한글 헤더도 인식)
# - 수준: 오류(DDL 에서 제외) / 경고(자동으로 고치거나, 빈칸이 있는 컬럼만 빼고 DDL 생성) / 참고
# ===================================================================================
import csv
import io
import math
import re
from collections import OrderedDict

ERROR, WARN, INFO = "오류", "경고", "참고"
NO_SCHEMA = "스키마명 없음"

# -----------------------------------------------------------------------------------
# 1. 헤더
# -----------------------------------------------------------------------------------
# 공백, '_', '-' 를 지우고 소문자로 비교한다.  예) "Data Type" == "data_type" == "datatype"
HEADER_ALIASES = OrderedDict([
    ("schema", ["Schema", "스키마", "스키마명", "schema_name"]),
    ("table", ["Table", "테이블명", "테이블", "테이블물리명", "table_name", "tablename"]),
    ("column", ["Column", "컬럼명", "컬럼", "칼럼명", "컬럼물리명", "column_name", "columnname"]),
    ("type", ["DataType", "Data Type", "데이터타입", "데이터 타입", "타입", "data_type", "type"]),
    ("sort", ["Sort", "순번", "순서", "컬럼순서", "컬럼순번", "seq", "ordinal", "column_id"]),
    ("length", ["Length", "길이", "데이터길이", "len"]),
    ("precision", ["Precision", "정밀도", "자릿수", "전체자릿수"]),
    ("scale", ["Scale", "소수점", "소수자릿수", "소수점자릿수"]),
    ("nullable", ["Nullable", "Null여부", "null_yn", "널여부", "null허용", "nullable_yn"]),
    ("comment", ["Comment", "컬럼한글명", "컬럼논리명", "논리명", "한글명", "컬럼설명", "설명"]),
    ("table_comment", ["Table Comment", "테이블한글명", "테이블논리명", "테이블설명"]),
    ("pk", ["PK_YN", "PK", "PK(Y/N)", "pk여부", "기본키"]),
    ("fk", ["FK_YN", "FK", "FK(Y/N)", "fk여부", "외래키"]),
    ("schema_note", ["스키마 비고"]),          # 'Bronze 설계 엑셀 읽기' 가 스키마를 못 정한 이유를 적는 열
])
REQUIRED_FIELDS = ("table", "column", "type")
FIELD_LABEL = {"schema": "Schema", "table": "Table", "column": "Column", "type": "DataType",
               "sort": "Sort", "length": "Length", "precision": "Precision", "scale": "Scale",
               "nullable": "Nullable", "comment": "컬럼한글명", "table_comment": "테이블한글명",
               "pk": "PK_YN", "fk": "FK_YN", "schema_note": "스키마 비고"}


def _norm(s):
    return re.sub(r"[\s_\-]", "", str(s or "")).lower()


def resolve_headers(headers, overrides=None):
    """엑셀 헤더 → {필드: 실제 헤더}. 필수 헤더가 없으면 ValueError."""
    by_norm = {}
    for h in headers:
        by_norm.setdefault(_norm(h), h)
    found = {}
    for field, names in HEADER_ALIASES.items():
        if overrides and overrides.get(field):
            if _norm(overrides[field]) in by_norm:
                found[field] = by_norm[_norm(overrides[field])]
                continue
        for n in names:
            if _norm(n) in by_norm:
                found[field] = by_norm[_norm(n)]
                break
    missing = [f for f in REQUIRED_FIELDS if f not in found]
    if missing:
        raise ValueError("필수 헤더가 없음: " + ", ".join(FIELD_LABEL[f] for f in missing)
                         + " / 받은 헤더: " + ", ".join(str(h) for h in headers))
    return found


def is_blank(v):
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):      # pandas 빈 셀(NaN)
        return True
    s = str(v).strip()
    return s == "" or s.lower() in ("nan", "none", "null", "nat")


def text(v):
    return "" if is_blank(v) else str(v).strip()


def parse_table_text(txt):
    """CSV/TSV/마크다운 표 텍스트 → 행(dict) 목록 (Langflow 가 엑셀을 텍스트로 넘겨줄 때 대비)."""
    lines = [ln for ln in (txt or "").splitlines() if ln.strip()]
    if not lines:
        return []
    if sum(1 for ln in lines if ln.strip().startswith("|")) >= 2:           # 마크다운 표
        cells = []
        for ln in (ln.strip() for ln in lines if ln.strip().startswith("|")):
            parts = [p.strip() for p in ln.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", p) for p in parts if p):
                continue
            cells.append(parts)
    else:
        try:
            delim = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=",\t;|").delimiter
        except csv.Error:
            delim = "\t" if "\t" in lines[0] else ","
        cells = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
    header = [h.strip() for h in cells[0]]
    rows = []
    for r in cells[1:]:
        r = list(r) + [""] * (len(header) - len(r))
        rows.append({header[i]: r[i] for i in range(len(header))})
    return rows


# -----------------------------------------------------------------------------------
# 2. 이름 규칙
# -----------------------------------------------------------------------------------
PRESTO_RESERVED = {
    "ALTER", "AND", "AS", "BETWEEN", "BY", "CASE", "CAST", "CONSTRAINT", "CREATE", "CROSS", "CUBE",
    "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "CURRENT_USER", "DEALLOCATE", "DELETE",
    "DESCRIBE", "DISTINCT", "DROP", "ELSE", "END", "ESCAPE", "EXCEPT", "EXECUTE", "EXISTS", "EXTRACT",
    "FALSE", "FOR", "FROM", "FULL", "GROUP", "GROUPING", "HAVING", "IN", "INNER", "INSERT", "INTERSECT",
    "INTO", "IS", "JOIN", "LEFT", "LIKE", "LOCALTIME", "LOCALTIMESTAMP", "NATURAL", "NORMALIZE", "NOT",
    "NULL", "ON", "OR", "ORDER", "OUTER", "PREPARE", "RECURSIVE", "RIGHT", "ROLLUP", "SELECT", "TABLE",
    "THEN", "TRUE", "UESCAPE", "UNION", "UNNEST", "USING", "VALUES", "WHEN", "WHERE", "WITH",
}
_NAME_OK = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_HANGUL = re.compile("[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
MAX_NAME_LEN = 128

# 공통 적재 컬럼 (DDL 옵션으로 맨 앞에 붙일 때. RAW DDL 과 같은 순서)
AUDIT_COLUMNS = [("btch_id", "varchar"), ("base_dt", "date"), ("ld_dtm", "timestamp"), ("src_sys_cd", "varchar")]


def schema_problem(name):
    """스키마명을 그대로 쓰기 어려운 이유 → (DDL 주석 문구, 검증 문구). 문제가 없으면 None.
    설계 단계라 테이블을 빼지 않고, 따옴표로 감싸 만든 뒤 주석으로 알린다."""
    if _HANGUL.search(name):
        return "영문 선언 필요", "에 한글이 있음 → 영문 선언 필요"
    if re.match(r"^[0-9]", name):
        return "수정 필요 (숫자로 시작)", "이 숫자로 시작 → 수정 필요"
    if not _NAME_OK.match(name):
        return "공백/특수문자 수정 필요", "에 공백/특수문자가 있음 → 수정 필요"
    if name.upper() in PRESTO_RESERVED:
        return "수정 필요 (Presto 예약어)", "는 Presto 예약어 → 수정 필요"
    return None


def check_name(name, kind):
    """→ [(수준, 메시지)]"""
    out = []
    if not _NAME_OK.match(name):
        if re.search(r"[^\x00-\x7f]", name):
            out.append((ERROR, f"{kind}명 '{name}' 에 한글/전각 문자 → 영문·숫자·_ 만"))
        elif re.match(r"^[0-9]", name):
            out.append((ERROR, f"{kind}명 '{name}' 이 숫자로 시작"))
        else:
            out.append((ERROR, f"{kind}명 '{name}' 에 공백/특수문자 → 영문·숫자·_ 만"))
        return out
    if name.upper() in PRESTO_RESERVED:
        out.append((ERROR, f"{kind}명 '{name}' 는 Presto 예약어 → 다른 이름 사용"))
    if name != name.lower():
        out.append((WARN, f"{kind}명 '{name}' 에 대문자 → 소문자 '{name.lower()}' 로 생성"))
    if len(name) > MAX_NAME_LEN:
        out.append((WARN, f"{kind}명이 {MAX_NAME_LEN}자를 넘음"))
    return out


# -----------------------------------------------------------------------------------
# 3. 데이터타입 검증 (Presto 타입 → Iceberg 테이블에 쓸 수 있는지)
# -----------------------------------------------------------------------------------
# Presto 에는 있지만 Iceberg 에 없거나, Presto 표기가 아닌 흔한 값 → (수준, 바꿀 타입, 설명)
NOT_PRESTO = {
    "string": "varchar", "text": "varchar", "character": "varchar", "nchar": "varchar",
    "varchar2": "varchar", "nvarchar2": "varchar", "clob": "varchar", "nclob": "varchar",
    "character varying": "varchar", "long varchar": "varchar",
    "tinyint": "integer", "smallint": "integer", "byte": "integer", "short": "integer",
    "long": "bigint", "int8": "bigint", "int4": "integer", "int2": "integer",
    "float": "real 또는 double", "float4": "real", "float8": "double", "number": "decimal(p,s)",
    "numeric": "decimal(p,s)", "money": "decimal(p,s)",
    "bool": "boolean", "bit": "boolean",
    "timestamptz": "timestamp with time zone", "timestamp_ntz": "timestamp", "timestamp_ltz": "timestamp with time zone",
    "blob": "varbinary", "bytea": "varbinary", "raw": "varbinary", "image": "varbinary",
    "json": "varchar", "xml": "varchar",
}
COMPLEX = ("array", "map", "row")

# 표준화팀 표준 타입 중 Presto Iceberg 와 이름이 다른 것 → 자동 변환 (오류 아님)
# 표준 타입: char, varchar, date, integer, decimal, biginteger, binary, timestamp, time
# 나머지(varchar, date, integer, decimal, timestamp, time)는 이름이 같아 그대로 쓴다.
STANDARD_TYPES = {"char": "varchar", "biginteger": "bigint", "binary": "varbinary"}
# 표준 타입은 아니지만 바꿔서 만들기로 정한 것 → 자동 변환 + 경고 (표준화팀 확인용)
NON_STANDARD_TYPES = {"nvarchar": ("varchar", ""),
                      "datetime": ("timestamp", ""), "datetime2": ("timestamp", ""), "smalldatetime": ("timestamp", ""),
                      "duration": ("integer", ", 값이 정수인지와 단위(초/분/시간) 확인")}


def to_int(v):
    """셀 값 → 정수. 비어 있으면 None, 정수가 아니면 ValueError."""
    if is_blank(v):
        return None
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, (int,)):
        return v
    if isinstance(v, float):
        if v != int(v):
            raise ValueError(v)
        return int(v)
    s = str(v).strip()
    if re.fullmatch(r"[+-]?\d+(\.0+)?", s):
        return int(float(s))
    raise ValueError(v)


DECIMAL_DEFAULT = (38, 18)        # decimal 의 정밀도와 스케일이 둘 다 비어 있을 때


def decimal_problem(raw, precision, scale):
    """정밀도/스케일이 잘못된 decimal → 이유, 아니면 None. 둘 다 비면 DECIMAL_DEFAULT, 하나만 비면 오류.
    Length 로 대신하지 않는다."""
    if not re.fullmatch(r"decimal\s*(\(\s*\))?", text(raw).lower()):         # decimal(18,2) 처럼 타입에 적혀 있으면 됨
        return None
    found = []
    for name, v in (("정밀도", precision), ("스케일", scale)):
        try:
            found.append(to_int(v))
        except ValueError:
            return f"decimal {name}가 숫자가 아님 ({text(v)})" if name == "정밀도" else f"decimal {name}이 숫자가 아님 ({text(v)})"
    p, s = found
    if p is None and s is None:
        return None
    if p is None:
        return "decimal 정밀도 없음"
    if p == 0:
        return "decimal 정밀도가 0"
    return "decimal 스케일 없음" if s is None else None


def validate_type(raw, precision=None, scale=None):
    """→ (DDL 에 쓸 타입 또는 None, [(수준, 메시지)])"""
    msgs = []
    t = re.sub(r"\s+", " ", text(raw)).lower()
    if not t:
        return None, [(ERROR, "데이터타입이 비어 있음")]

    # Precision / Scale 열
    p_col = s_col = None
    try:
        p_col = to_int(precision)
    except ValueError:
        msgs.append((ERROR, f"Precision '{precision}' 이 정수가 아님"))
        p_col = "bad"
    try:
        s_col = to_int(scale)
    except ValueError:
        msgs.append((ERROR, f"Scale '{scale}' 이 정수가 아님"))
        s_col = "bad"

    # 복합 타입: 그대로 사용
    if re.match(r"^(%s)\s*\(" % "|".join(COMPLEX), t):
        if t.count("(") != t.count(")"):
            return None, msgs + [(ERROR, f"'{raw}': 괄호가 맞지 않음")]
        return t, msgs + [(INFO, f"{t}: 복합 타입 — 내부 타입은 직접 확인")]

    m = re.match(r"^([a-z][a-z0-9_ ]*?)\s*(?:\(\s*([^)]*)\))?\s*(with time zone|without time zone)?$", t)
    if not m:
        return None, msgs + [(ERROR, f"'{raw}': 타입 형식을 해석할 수 없음")]
    base, args, tz = m.group(1).strip(), m.group(2), m.group(3)
    arg_list = [a.strip() for a in args.split(",")] if args is not None else []
    if tz:
        base = f"{base} {tz}"

    def ignore_ps():
        if p_col not in (None, "bad") or s_col not in (None, "bad"):
            msgs.append((INFO, f"{base} 는 Precision/Scale 을 쓰지 않음 → 무시"))

    if base in STANDARD_TYPES:
        if base == "biginteger" and arg_list:
            return None, msgs + [(ERROR, f"'{raw}': biginteger 는 괄호 인자를 받지 않음")]
        return STANDARD_TYPES[base], msgs + [(INFO, f"표준 타입 {t} → {STANDARD_TYPES[base]} 로 변환")]

    if base in NON_STANDARD_TYPES:
        to, note = NON_STANDARD_TYPES[base]
        return to, msgs + [(WARN, f"표준 타입 아님: {t} → {to} 로 변환{note}")]

    if base in NOT_PRESTO:
        return None, msgs + [(ERROR, f"'{raw}': Presto Iceberg 타입이 아님 → {NOT_PRESTO[base]}")]

    if base in ("boolean", "bigint", "real", "double", "date", "varbinary"):
        if arg_list:
            return None, msgs + [(ERROR, f"'{raw}': {base} 는 괄호 인자를 받지 않음")]
        ignore_ps()
        return base, msgs
    if base in ("integer", "int"):
        if arg_list:
            return None, msgs + [(ERROR, f"'{raw}': integer 는 괄호 인자를 받지 않음")]
        if base == "int":
            msgs.append((INFO, "int → integer 로 표기 통일"))
        ignore_ps()
        return "integer", msgs
    if base == "double precision":
        msgs.append((WARN, "double precision → double 로 생성"))
        return "double", msgs
    if base == "uuid":
        ignore_ps()
        return "uuid", msgs + [(INFO, "uuid: Presto 버전에 따라 Iceberg 미지원일 수 있음")]
    if base == "varchar":
        if arg_list:
            msgs.append((WARN, f"{t}: Iceberg 문자열은 길이가 없음 → varchar 로 생성"))
        elif p_col not in (None, "bad"):
            msgs.append((INFO, "varchar 는 길이를 쓰지 않음 → Precision 무시"))
        return "varchar", msgs
    if base in ("timestamp", "timestamp without time zone"):
        if arg_list:
            msgs.append((WARN, f"{t}: Iceberg timestamp 는 마이크로초 고정 → timestamp 로 생성"))
        elif base != "timestamp":
            msgs.append((INFO, f"{base} → timestamp 로 표기 통일"))
        ignore_ps()
        return "timestamp", msgs
    if base == "timestamp with time zone":
        if arg_list:
            msgs.append((WARN, f"{t}: 정밀도 표기 제거 → timestamp with time zone 으로 생성"))
        ignore_ps()
        return "timestamp with time zone", msgs + [(INFO, "timestamp with time zone: Presto 버전에 따라 미지원일 수 있음")]
    if base in ("time", "time without time zone"):
        if arg_list:
            msgs.append((WARN, f"{t}: 정밀도 표기 제거 → time 으로 생성"))
        ignore_ps()
        return "time", msgs + [(INFO, "time: Presto 버전에 따라 Iceberg 미지원일 수 있음")]
    if base == "decimal":
        return _validate_decimal(raw, arg_list, p_col, s_col, msgs)
    return None, msgs + [(ERROR, f"'{raw}': Presto Iceberg 에서 쓸 수 없는 타입")]


def _validate_decimal(raw, arg_list, p_col, s_col, msgs):
    p_in = s_in = None
    if arg_list:
        try:
            p_in = to_int(arg_list[0])
            s_in = to_int(arg_list[1]) if len(arg_list) > 1 else 0
            if len(arg_list) > 2:
                raise ValueError
        except ValueError:
            return None, msgs + [(ERROR, f"'{raw}': decimal(p,s) 형식이 아님")]
    if "bad" in (p_col, s_col):
        return None, msgs
    if p_in is not None:
        if (p_col is not None and p_col != p_in) or (s_col is not None and s_col != s_in):
            msgs.append((WARN, f"데이터타입 decimal({p_in},{s_in}) 와 Precision/Scale 열({p_col},{s_col}) 이 다름 "
                               "→ 데이터타입 값으로 생성"))
        p, s = p_in, s_in
    else:
        p, s = p_col, s_col
        if p is None and s is None:
            p, s = DECIMAL_DEFAULT
            msgs.append((INFO, f"Precision, Scale 이 둘 다 비어 있음 → decimal({p},{s})"))
        elif p is None:
            return None, msgs + [(ERROR, "decimal 인데 Precision 이 없음")]
        elif s is None:
            return None, msgs + [(ERROR, "decimal 인데 Scale 이 없음")]
    if not 1 <= p <= 38:
        return None, msgs + [(ERROR, f"decimal({p},{s}): Precision 은 1~38")]
    if not 0 <= s <= p:
        return None, msgs + [(ERROR, f"decimal({p},{s}): Scale 은 0~Precision")]
    return f"decimal({p},{s})", msgs


# -----------------------------------------------------------------------------------
# 4. 전체 검증
# -----------------------------------------------------------------------------------
class Issue:
    def __init__(self, level, row_no, table, column, value, message):
        self.level, self.row_no, self.table, self.column = level, row_no, table, column
        self.value, self.message = value, message

    def as_dict(self):
        return OrderedDict([("수준", self.level), ("행", self.row_no if self.row_no else ""),
                            ("테이블", self.table), ("컬럼", self.column), ("입력값", self.value),
                            ("내용", self.message)])


class ColumnSpec:
    def __init__(self, row_no, schema, table, column, raw_type, data_type, precision, scale,
                 comment, table_comment, pk, sort=None, length="", nullable=None, fk=False):
        self.row_no, self.schema, self.table, self.column = row_no, schema, table, column
        self.raw_type, self.data_type = raw_type, data_type
        self.precision, self.scale = precision, scale
        self.comment, self.table_comment, self.pk = comment, table_comment, pk
        self.sort, self.length, self.nullable, self.fk = sort, length, nullable, fk
        self.ok = True
        self.missing = []          # 빈칸이라 이 컬럼만 빼는 이유. 예) ['속성순번 없음']
        self.schema_note = ""      # 스키마가 빈 이유. 예) '맵핑된 스키마명 없음'

    @property
    def table_key(self):
        return (self.schema.lower(), self.table.lower())


def _yn(v):
    s = text(v).lower()
    return s in ("y", "yes", "true", "1", "o", "pk", "fk", "●", "v")


def _nullable(v):
    """Nullable 셀 → True(NULL 허용) / False(NOT NULL) / None(비어 있음) / 'bad'(알 수 없는 값)"""
    s = text(v).lower()
    if not s:
        return None
    if s in ("y", "yes", "true", "1", "null", "o"):
        return True
    if s in ("n", "no", "false", "0", "not null", "notnull", "x"):
        return False
    return "bad"


def ordered(cols):
    """Sort 가 모두 있으면 Sort 순서, 아니면 입력 순서."""
    if cols and all(isinstance(c.sort, int) for c in cols):
        return sorted(cols, key=lambda c: (c.sort, c.row_no))
    return list(cols)


class Result:
    def __init__(self):
        self.issues = []
        self.columns = []          # 모든 행 (ok=False 포함)
        self.no_column = OrderedDict()   # 테이블 키 → [(행, 스키마, 테이블)] 컬럼명이 빈 행
        self.no_table = []         # [(행, 컬럼)] 테이블명이 빈 행
        self.table_error = {}      # 테이블 키 → 테이블 전체를 빼는 이유 (테이블명 오류)
        self.header_error = ""

    def add(self, level, row_no, table, column, value, message):
        self.issues.append(Issue(level, row_no, table, column, value, message))

    def count(self, level):
        return sum(1 for i in self.issues if i.level == level)

    @property
    def tables(self):
        """(schema, table) 소문자 키 → [ColumnSpec] (입력 순서. 컬럼 순서는 ordered() 로)"""
        out = OrderedDict()
        for c in self.columns:
            if c.table:
                out.setdefault(c.table_key, []).append(c)
        return out

    def table_has_error(self, key):
        """빈칸 때문에 빠지는 컬럼(missing)은 오류로 보지 않는다."""
        return any(not c.ok and not c.missing for c in self.tables.get(key, [])) or any(
            i.level == ERROR and i.row_no is None and i.table.lower() == _display(*key).lower()
            for i in self.issues)

    def summary(self):
        tables = self.tables
        bad = sum(1 for k in tables if self.table_has_error(k))
        return (f"테이블 {len(tables)}개 / 컬럼 {len(self.columns)}개 검증 · 오류 {self.count(ERROR)} · "
                f"경고 {self.count(WARN)} · 참고 {self.count(INFO)} · 오류 있는 테이블 {bad}개")

    def report_text(self, show_info=True):
        if self.header_error:
            return "❌ " + self.header_error
        lines = [("✅ " if not self.count(ERROR) else "❌ ") + self.summary()]
        for level in (ERROR, WARN, INFO):
            items = [i for i in self.issues if i.level == level]
            if not items or (level == INFO and not show_info):
                continue
            lines += ["", f"[{level}] {len(items)}건"]
            for i in items:
                lines.append("- " + _issue_line(i))
        return "\n".join(lines)

    def error_brief(self, limit=10):
        """중단 메시지용: 요약 + 오류 앞부분."""
        if self.header_error:
            return self.header_error
        errs = [i for i in self.issues if i.level == ERROR]
        lines = [self.summary()]
        for i in errs[:limit]:
            lines.append("- " + _issue_line(i))
        if len(errs) > limit:
            lines.append(f"... 외 {len(errs) - limit}건 (검증 결과 출력 참고)")
        return "\n".join(lines)

    def issue_rows(self):
        return [i.as_dict() for i in self.issues]

    def clean_rows(self):
        """정리된 데이터 (다음 컴포넌트 입력용). 데이터타입은 DDL 에 쓸 표기로 바뀌어 있다."""
        out = []
        by_row = {}
        for i in self.issues:
            if i.row_no:
                by_row.setdefault(i.row_no, []).append(i.level)
        for cols in self.tables.values():
            for c in ordered(cols):
                levels = by_row.get(c.row_no, [])
                status = ERROR if ERROR in levels else WARN if WARN in levels else "정상"
                out.append(OrderedDict([
                    ("행", c.row_no), ("Schema", c.schema), ("Table", c.table), ("Column", c.column),
                    ("Sort", c.sort if isinstance(c.sort, int) else ""),
                    ("DataType", c.data_type or c.raw_type), ("원래 DataType", c.raw_type),
                    ("Length", c.length),
                    ("Precision", c.precision if c.precision is not None else ""),
                    ("Scale", c.scale if c.scale is not None else ""),
                    ("Nullable", "" if c.nullable in (None, "bad") else ("Y" if c.nullable else "N")),
                    ("PK_YN", "Y" if c.pk else ""), ("FK_YN", "Y" if c.fk else ""),
                    ("컬럼한글명", c.comment), ("테이블한글명", c.table_comment),
                    ("검증", status),
                ]))
        return out


def _issue_line(i):
    """검증 결과 한 줄: '테이블명 - 컬럼 : 사유' (테이블 단위는 '테이블명 : 사유', 전체는 '사유')"""
    table = i.table.rsplit(".", 1)[-1] if i.table else ""
    if table and i.column:
        return f"{table} - {i.column} : {i.message}"
    if table:
        return f"{table} : {i.message}"
    return i.message


def _display(schema, table):
    return f"{schema}.{table}" if schema else table


def validate_rows(rows, header_overrides=None, default_schema="", audit_columns=False, first_row_no=2,
                  require_schema=False):
    """행(dict) 목록 검증 → Result"""
    res = Result()
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if not rows:
        res.header_error = "입력 데이터가 비어 있음 (앞 노드의 출력 확인)"
        res.add(ERROR, None, "", "", "", res.header_error)
        return res
    headers = []
    for r in rows:
        for h in r.keys():
            if h not in headers:
                headers.append(h)
    try:
        hm = resolve_headers(headers, header_overrides)
    except ValueError as e:
        res.header_error = str(e)
        res.add(ERROR, None, "", "", "", str(e))
        return res
    if "precision" not in hm:
        res.add(INFO, None, "", "", "", "Precision 열이 없음 → 자릿수가 없는 decimal 은 decimal(%d,%d)" % DECIMAL_DEFAULT)
    if "length" in hm:
        res.add(INFO, None, "", "", "", "Length 는 DDL 에 쓰지 않음 (Iceberg varchar 는 길이 없음)")
    if "fk" in hm:
        res.add(INFO, None, "", "", "", "FK_YN 은 DDL 에 쓰지 않음 (Iceberg/Presto 는 FK 제약 미지원)")

    get = lambda r, f: r.get(hm[f]) if f in hm else None       # noqa: E731
    # 속성순번 빈칸을 따지는 경우: 설계 엑셀 템플릿이거나, Sort 열에 값이 하나라도 있을 때
    use_sort = "sort" in hm and ("schema_note" in hm or any(not is_blank(get(r, "sort")) for r in rows))
    for idx, r in enumerate(rows):
        row_no = first_row_no + idx
        if all(is_blank(v) for v in r.values()):
            continue
        table, column, raw_type = text(get(r, "table")), text(get(r, "column")), text(get(r, "type"))
        schema = re.sub(r"\s+", " ", text(get(r, "schema")))      # 칸 안의 줄바꿈도 공백으로
        if not schema and "." in table:                         # 'bronze.tbl' 형태
            schema, table = table.rsplit(".", 1)
        schema = schema or (default_schema or "")
        if not table:
            res.add(ERROR, row_no, "", column, "", "테이블명 없음 → 행 제외")
            res.no_table.append((row_no, column))
            continue
        if not column:
            res.add(WARN, row_no, _display(schema, table), "", "", f"칼럼명(영문) 없음 (엑셀 {row_no}행) → 컬럼 제외")
            res.no_column.setdefault((schema.lower(), table.lower()), []).append((row_no, schema, table))
            continue
        prec, sc, ln = get(r, "precision"), get(r, "scale"), get(r, "length")
        dtype, tmsgs = validate_type(raw_type, prec, sc)
        p_out = s_out = None
        if dtype and dtype.startswith("decimal("):
            p_out, s_out = (int(x) for x in dtype[8:-1].split(","))
        sort_raw, sort = get(r, "sort"), None
        missing = []                                            # 빈칸이면 오류로 막지 않고 그 컬럼만 뺀다
        try:
            sort = to_int(sort_raw)
            if sort is None and use_sort:
                missing.append("속성순번 없음")
        except ValueError:
            missing.append(f"속성순번이 숫자가 아님 ({text(sort_raw)})")
        if not raw_type:
            missing.append("데이터 타입 없음")
        bad_dec = decimal_problem(raw_type, prec, sc)
        if missing or bad_dec:
            tmsgs = [m for m in tmsgs if m[0] != ERROR] + [(WARN, f"{x} → 컬럼 제외") for x in missing]
        if bad_dec:                                             # 오류로 남기되 테이블은 살리고 그 컬럼만 뺀다
            tmsgs.append((ERROR, f"{bad_dec} → 컬럼 제외"))
            missing.append(bad_dec)
        nul = _nullable(get(r, "nullable"))
        if nul == "bad":
            tmsgs = tmsgs + [(WARN, f"Nullable '{text(get(r, 'nullable'))}' 을 알 수 없음 (Y/N) → NULL 허용으로 봄")]
        spec = ColumnSpec(row_no, schema, table, column, raw_type, dtype, p_out, s_out,
                          text(get(r, "comment")), text(get(r, "table_comment")), _yn(get(r, "pk")),
                          sort=sort, length=text(ln), nullable=nul, fk=_yn(get(r, "fk")))
        spec.missing, spec.schema_note = missing, text(get(r, "schema_note"))
        if missing:
            spec.ok = False
        res.columns.append(spec)
        disp = _display(schema, table)
        for level, msg in check_name(column, "컬럼") + tmsgs:
            res.add(level, row_no, disp, column, raw_type, msg)
            if level == ERROR:
                spec.ok = False
        if dtype is None:
            spec.ok = False

    # 테이블 단위
    names_seen = {}
    odd_schemas = OrderedDict()                                  # 스키마명 → 테이블 수
    for key, cols in res.tables.items():
        disp = _display(cols[0].schema, cols[0].table)
        first = cols[0].row_no
        for nm, kind in ((cols[0].table, "테이블"), (cols[0].schema, "스키마")):
            if nm and kind == "스키마" and schema_problem(nm):
                odd_schemas[nm] = odd_schemas.get(nm, 0) + 1
            elif nm:
                for level, msg in check_name(nm, kind):
                    res.add(level, first, disp, "", nm, msg)
                    if level == ERROR:
                        res.table_error.setdefault(key, msg)
                        for c in cols:
                            c.ok = False
        # 대소문자만 다른 테이블명 표기 혼용
        spellings = sorted({c.table for c in cols})
        if len(spellings) > 1:
            res.add(WARN, first, disp, "", ", ".join(spellings), "같은 테이블명이 대소문자만 다르게 섞여 있음 → 하나로 생성")
        # 테이블이 엑셀에서 떨어져 두 번 나오면 (복사 실수 가능성)
        rows_no = [c.row_no for c in cols]
        gaps = [b for a, b in zip(rows_no, rows_no[1:]) if b - a > 1
                and any(o.row_no in range(a + 1, b) and o.table_key != key for o in res.columns)]
        if gaps:
            res.add(INFO, gaps[0], disp, "", "", "같은 테이블이 엑셀에서 떨어진 위치에 다시 나옴 (순서는 입력 순서대로)")
        if require_schema and not cols[0].schema:
            res.add(ERROR, first, disp, "", "", f"{cols[0].schema_note or NO_SCHEMA} → 테이블 제외")
            for c in cols:
                c.ok = False
            names_seen[key] = disp
        # Sort
        if "sort" in hm:
            ints = sorted(c.sort for c in cols if isinstance(c.sort, int))
            dup = sorted({s for s in ints if ints.count(s) > 1})
            if dup:
                res.add(WARN, first, disp, "", ", ".join(map(str, dup)), "속성순번(Sort)이 중복 → 같은 값은 입력 순서로 생성")
            elif ints and ints != list(range(ints[0], ints[0] + len(ints))):
                res.add(INFO, first, disp, "", "", "속성순번(Sort)이 연속되지 않음 (순서만 사용)")
        # 컬럼 중복
        seen = {}
        for c in cols:
            if c.missing:                                       # 어차피 빠지는 컬럼은 중복으로 보지 않음
                continue
            k = c.column.lower()
            if k in seen:
                res.add(ERROR, c.row_no, disp, c.column, "", f"컬럼명 중복 ({seen[k]}행과 같음)")
                c.ok = False
            else:
                seen[k] = c.row_no
        if audit_columns:
            for c in cols:
                if c.column.lower() in {n for n, _ in AUDIT_COLUMNS}:
                    res.add(ERROR, c.row_no, disp, c.column, "", "공통 적재 컬럼과 이름이 같음")
                    c.ok = False
        # 테이블 한글명이 행마다 다름
        tcs = [c.table_comment for c in cols if c.table_comment]
        if len(set(tcs)) > 1:
            res.add(WARN, first, disp, "", " / ".join(sorted(set(tcs))), "테이블한글명이 행마다 다름 → 첫 값 사용")
        # PK 컬럼
        for c in cols:
            if c.pk and c.data_type in ("real", "double"):
                res.add(WARN, c.row_no, disp, c.column, c.raw_type, "PK 컬럼이 실수형(real/double) → 비교·MERGE 오차 주의")
            if c.pk and c.nullable is True:
                res.add(WARN, c.row_no, disp, c.column, "Y", "PK 컬럼인데 Nullable = Y")
        if key not in names_seen and key not in res.table_error and not any(c.ok for c in cols):
            res.add(ERROR, None, disp, "", "", "정상 컬럼이 하나도 없음 (모든 컬럼이 오류이거나 빈칸) → 테이블 제외")
        names_seen.setdefault(key, disp)
    for nm, n in odd_schemas.items():
        res.add(WARN, None, "", "", nm, f"스키마명 '{nm}' {schema_problem(nm)[1]} (테이블 {n}개)")
    return res


# -----------------------------------------------------------------------------------
# 5. DDL 생성
# -----------------------------------------------------------------------------------
def sql_str(value):
    return "'" + str(value).replace("'", "''") + "'"


def quote_ident(name):
    if _NAME_OK.match(name) and name.upper() not in PRESTO_RESERVED:
        return name
    return '"' + name.replace('"', '""') + '"'


def parse_properties(txt):
    """'key=value' 줄 목록 → [(key, value)]. 값이 숫자·ARRAY[...]·따옴표면 그대로, 아니면 문자열로."""
    out = []
    for line in (txt or "").splitlines():
        line = line.strip().rstrip(",")
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = (x.strip() for x in line.split("=", 1))
        if not (re.fullmatch(r"-?\d+(\.\d+)?", v) or v.upper().startswith("ARRAY[") or v.startswith("'")
                or v.upper() in ("TRUE", "FALSE")):
            v = sql_str(v)
        out.append((k, v))
    return out


class DDLOptions:
    def __init__(self, catalog="", schema="", if_not_exists=True, file_format="PARQUET", table_properties="",
                 skip_error_tables=True, audit_columns=False, column_comment=True, not_null=False,
                 partition_by_base_dt=False, require_schema=False):
        self.catalog = (catalog or "").strip()
        self.schema = (schema or "").strip()
        self.if_not_exists = if_not_exists
        self.file_format = (file_format or "").strip()
        self.table_properties = parse_properties(table_properties)
        self.skip_error_tables = skip_error_tables
        self.audit_columns = audit_columns
        self.column_comment = column_comment
        self.not_null = not_null
        self.partition_by_base_dt = partition_by_base_dt      # audit_columns 를 켰을 때만 적용
        self.require_schema = require_schema


class DDLResult:
    def __init__(self, validation):
        self.validation = validation
        self.statements = []
        self.created = []          # (테이블, 컬럼 수, 뺀 컬럼 수)
        self.skipped = []          # (테이블, 사유)

    def excluded_comment(self):
        """SQL 맨 위에 붙일 주석: DDL 을 만들지 않은 테이블과 이유"""
        lines = []
        if self.skipped:
            lines.append(f"-- ===== DDL 을 만들지 않은 테이블 {len(self.skipped)}개 =====")
            lines += [_comment_line(f"{disp.rsplit('.', 1)[-1]} : {why}") for disp, why in self.skipped]
        if self.validation.no_table:
            lines.append(f"-- ===== 테이블명(영문)이 없어 읽지 못한 행 {len(self.validation.no_table)}개 =====")
            lines += [_comment_line(f"엑셀 {row}행 : 테이블명(영문) 없음" + (f" (컬럼 {col})" if col else ""))
                      for row, col in self.validation.no_table]
        return "\n".join(lines)

    def sql(self):
        parts = [p for p in [self.excluded_comment()] + self.statements if p]
        return "\n\n".join(parts) + ("\n" if parts else "")

    def summary(self):
        return (f"DDL {len(self.created)}개 생성 · 제외 테이블 {len(self.skipped)}개 · "
                f"검증 오류 {self.validation.count(ERROR)} / 경고 {self.validation.count(WARN)}")

    def table_rows(self):
        rows = [OrderedDict([("테이블", t), ("컬럼 수", n), ("결과", f"생성 (컬럼 {d}개 제외)" if d else "생성")])
                for t, n, d in self.created]
        rows += [OrderedDict([("테이블", t), ("컬럼 수", ""), ("결과", "제외: " + why)]) for t, why in self.skipped]
        return rows


def _comment_line(s):
    """SQL 주석 한 줄. 줄바꿈이 있으면 주석 밖으로 나가므로 한 줄로 편다."""
    return "-- " + re.sub(r"\s+", " ", str(s)).strip()


def render_table(cols, opt, notes=(), dropped_pks=()):
    c0 = cols[0]
    schema = (c0.schema or opt.schema).lower()
    parts = [p for p in (opt.catalog, schema, c0.table.lower()) if p]
    full = ".".join(quote_ident(p) for p in parts)
    lines = []
    cols = ordered(cols)
    if schema and schema_problem(schema):
        lines.append(f"-- ***스키마명 {schema_problem(schema)[0]}!!")
    lines += [_comment_line(n) for n in notes]
    lines.append(f"CREATE TABLE {'IF NOT EXISTS ' if opt.if_not_exists else ''}{full} (")
    body = []
    if opt.audit_columns:
        body += [f"    {n} {t}" for n, t in AUDIT_COLUMNS]
    for c in cols:
        line = f"    {quote_ident(c.column.lower())} {c.data_type}"
        if opt.not_null and c.nullable is False:
            line += " NOT NULL"
        if opt.column_comment and c.comment:
            line += f" COMMENT {sql_str(c.comment)}"
        body.append(line)
    lines.append(",\n".join(body))
    lines.append(")")
    # Iceberg/Presto 는 PK 제약이 없어 테이블 COMMENT 에 적는다. 테이블 한글명이 있으면 그 뒤에 붙인다
    pks = [c.column.lower() for c in cols if c.pk] + [f"{n}(제외됨)" for n in dropped_pks]
    tc = next((c.table_comment for c in cols if c.table_comment), "")
    lines.append("COMMENT " + sql_str(f"{tc + ' / ' if tc else ''}PK : {', '.join(pks) or '없음'}"))
    props = []
    if opt.file_format:
        props.append(("format", sql_str(opt.file_format.upper())))
    props += [(k, v) for k, v in opt.table_properties if k.lower() != "format" or not opt.file_format]
    if opt.audit_columns and opt.partition_by_base_dt and "partitioning" not in {k.lower() for k, _ in props}:
        props.append(("partitioning", "ARRAY['base_dt']"))
    if props:
        lines.append("WITH (\n" + ",\n".join(f"    {k} = {v}" for k, v in props) + "\n)")
    return "\n".join(lines) + ";"


def _first_error(v, disp):
    """제외 사유에 붙일 첫 오류: ' (컬럼: 내용)'. 더 있으면 '외 N건'"""
    dropped = {c.row_no for c in v.columns if c.missing}         # 그 컬럼만 빠지는 것은 테이블을 뺀 이유가 아님
    errs = [i for i in v.issues if i.level == ERROR and i.table == disp and i.row_no is not None and i.row_no not in dropped]
    if not errs:
        return ""
    i = errs[0]
    return f" ({i.column + ': ' if i.column else ''}{i.message}{f' 외 {len(errs) - 1}건' if len(errs) > 1 else ''})"


def _column_notes(v, key, cols):
    """DDL 위 주석에 적을, 빠진 컬럼과 이유"""
    out = []
    for c in cols:
        if c.ok:
            continue
        why = ", ".join(c.missing) or next(
            (i.message for i in v.issues if i.level == ERROR and i.row_no == c.row_no and i.column == c.column), "오류")
        out.append(f"{c.column.lower()} : {why} (컬럼 제외)")
    out += [f"엑셀 {row}행 : 칼럼명(영문) 없음 (컬럼 제외)" for row, _, _ in v.no_column.get(key, [])]
    return out


def build_ddl(rows, opt=None, header_overrides=None):
    opt = opt or DDLOptions()
    v = validate_rows(rows, header_overrides, default_schema=opt.schema, audit_columns=opt.audit_columns,
                      require_schema=opt.require_schema)
    res = DDLResult(v)
    if v.header_error:
        return res
    for key, cols in v.tables.items():
        disp = _display(cols[0].schema, cols[0].table)
        has_err = v.table_has_error(key)
        good = [c for c in cols if c.ok]
        if opt.require_schema and not cols[0].schema:
            res.skipped.append((disp, cols[0].schema_note or NO_SCHEMA))
            continue
        if key in v.table_error:
            res.skipped.append((disp, v.table_error[key]))
            continue
        if not good:
            if all(c.missing for c in cols):
                why = ", ".join(OrderedDict.fromkeys(m for c in cols for m in c.missing))
                res.skipped.append((disp, f"만들 수 있는 컬럼이 없음 ({why})"))
            else:
                res.skipped.append((disp, "만들 수 있는 컬럼이 없음" + _first_error(v, disp)))
            continue
        if has_err and opt.skip_error_tables:
            res.skipped.append((disp, "오류 있음" + _first_error(v, disp)))
            continue
        notes = _column_notes(v, key, cols)
        res.statements.append(render_table(good, opt, notes, [c.column.lower() for c in cols if c.pk and not c.ok]))
        res.created.append((disp, len(good), len(notes)))
    for key, items in v.no_column.items():                      # 모든 행에 컬럼명이 없는 테이블
        if key not in v.tables:
            res.skipped.append((_display(items[0][1], items[0][2]), "만들 수 있는 컬럼이 없음 (칼럼명(영문) 없음)"))
    return res


# 두 컴포넌트가 함께 쓰는 입력 처리 (build.py 가 각 파일에 넣어 준다)


def _looks_like_dataframe(obj) -> bool:
    return hasattr(obj, "to_dict") and hasattr(obj, "columns") and hasattr(obj, "iterrows")


def _is_row_dict(d: dict) -> bool:
    try:
        resolve_headers(list(d.keys()))
        return True
    except ValueError:
        return False


def collect_rows(items) -> list:
    """Langflow 입력(DataFrame / Data / Message / 문자열, 단일 또는 리스트) → 행(dict) 목록."""
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        items = [items]
    rows = []
    for item in items:
        if item is None:
            continue
        if _looks_like_dataframe(item):                       # Langflow DataFrame(pandas)
            rows.extend(item.to_dict(orient="records"))
            continue
        if isinstance(item, (list, tuple)):
            rows.extend(collect_rows(list(item)))
            continue
        data = item if isinstance(item, dict) else getattr(item, "data", None)
        if isinstance(data, dict) and data:                    # Data(행 하나) 또는 Data(text=표)
            if _is_row_dict(data):
                rows.append(dict(data))
                continue
            txt = data.get("text") or data.get("content")
            if txt:
                rows.extend(parse_table_text(str(txt)))
                continue
        txt = getattr(item, "text", None)
        if txt is None and isinstance(item, str):
            txt = item
        if txt:                                                # Message / 문자열 (CSV, TSV, 마크다운 표)
            rows.extend(parse_table_text(str(txt)))
    return rows


def header_overrides(value) -> dict:
    """헤더 매핑 입력(JSON) → dict. 비어 있으면 {}."""
    import json
    value = (value or "").strip()
    if not value:
        return {}
    try:
        d = json.loads(value)
    except ValueError as e:
        raise ValueError(f"헤더 매핑 JSON 형식 오류: {e}")
    return {str(k): str(v) for k, v in d.items()}


class BronzeIcebergDDL(Component):
    display_name = "Bronze Iceberg DDL"
    description = ("Bronze 설계 데이터로 Iceberg(Presto) CREATE TABLE 문을 만든다. "
                   "시스템 컬럼 4개를 맨 앞에 넣고 Sort 순서로 컬럼을 놓는다. 검증을 같이 돌려 오류 테이블/컬럼은 제외한다.")
    icon = "table"
    name = "BronzeIcebergDDL"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="설계 데이터",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="'Bronze 설계 엑셀 읽기' 의 설계 데이터 (또는 Read File 결과)",
        ),
        MessageTextInput(name="catalog", display_name="카탈로그", value="",
                         info="watsonx.data Iceberg 카탈로그 이름 (비우면 생략)"),
        BoolInput(name="skip_error_tables", display_name="오류 있는 테이블은 제외", value=True,
                  info="타입·이름이 잘못된 컬럼이 있을 때. 끄면 그 컬럼만 빼고 생성 (주석으로 표시). 빈칸이 있는 컬럼은 이 옵션과 상관없이 그 컬럼만 뺌"),
        BoolInput(name="partition_by_base_dt", display_name="base_dt 파티션", value=True,
                  info="WITH 에 partitioning = ARRAY['base_dt'] 추가"),
        BoolInput(name="not_null", display_name="Nullable = N 이면 NOT NULL", value=False, advanced=True,
                  info="Presto Iceberg 의 NOT NULL 지원 여부를 확인한 뒤 켜기. 끄면 Nullable 은 DDL 에 반영 안 함"),
        BoolInput(name="column_comment", display_name="컬럼 COMMENT 추가", value=True, advanced=True),
        BoolInput(name="if_not_exists", display_name="IF NOT EXISTS", value=True, advanced=True),
        MessageTextInput(name="file_format", display_name="파일 포맷", value="PARQUET", advanced=True),
        MultilineInput(name="table_properties", display_name="추가 테이블 속성", value="", advanced=True,
                       info="한 줄에 key=value. 예) format_version=2. partitioning 을 적으면 base_dt 파티션 대신 사용"),
        MultilineInput(name="header_mapping", display_name="헤더 매핑(JSON)", value="", advanced=True,
                       info='헤더 이름이 다를 때. 예) {"table": "TBL_NM", "column": "COL_NM", "type": "TYPE"}'),
    ]

    outputs = [
        Output(display_name="DDL", name="ddl", method="build_sql"),
        Output(display_name="생성 결과", name="tables", method="build_tables"),
    ]

    def _build(self):
        opt = DDLOptions(
            catalog=getattr(self, "catalog", "") or "",
            if_not_exists=bool(getattr(self, "if_not_exists", True)),
            file_format=getattr(self, "file_format", "PARQUET") or "",
            table_properties=getattr(self, "table_properties", "") or "",
            skip_error_tables=bool(getattr(self, "skip_error_tables", True)),
            audit_columns=True,                     # 시스템 컬럼 4개는 항상 맨 앞에
            partition_by_base_dt=bool(getattr(self, "partition_by_base_dt", True)),
            require_schema=True,                    # 스키마는 엑셀의 Schema 열만 사용
            column_comment=bool(getattr(self, "column_comment", True)),
            not_null=bool(getattr(self, "not_null", False)),
        )
        res = build_ddl(collect_rows(self.metadata), opt, header_overrides(getattr(self, "header_mapping", "")))
        self.status = res.validation.header_error or res.summary()
        return res

    def build_sql(self) -> Message:
        res = self._build()
        if res.validation.header_error:
            return Message(text="-- " + res.validation.header_error)
        return Message(text=res.sql() or "-- 생성된 DDL 없음 (검증 결과 확인)")

    def build_tables(self) -> DataFrame:
        rows = self._build().table_rows()
        return DataFrame(rows if rows else [{"테이블": "", "컬럼 수": "", "결과": "없음"}])
