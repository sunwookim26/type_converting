"""Iceberg DDL 생성기 · Oracle 11.2.0.4  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣는다.
입력  : 엑셀 파싱 결과 (헤더: Schema, Table, Column, Data Type, Max Length, Precision, Scale, PK(Y/N), Nullable(Y/N))
출력  : 원천 DDL(텍스트), Iceberg DDL(텍스트), 매핑 리포트(표)

수정은 ddlconv/core.py, langflow_component/raw/component_template.py 에서 하고
`python tools/build_langflow_component.py` 로 다시 생성한다.
"""
import json

from langflow.custom import Component
from langflow.io import BoolInput, DropdownInput, HandleInput, MessageTextInput, MultilineInput, Output
from langflow.schema import Data, DataFrame
from langflow.schema.message import Message


# ===================================================================================
# ddlconv core: 원천 테이블/컬럼 메타데이터 → 원천 DDL / Iceberg DDL / 매핑 리포트
#
# - 표준 라이브러리만 사용 (Langflow 커스텀 컴포넌트에 그대로 붙여 넣을 수 있게)
# - 흐름: 행(dict) 목록 → Table/Column → 중간(canonical) 타입 → 타겟 타입 렌더링
# - 타입 규칙 추가/수정은 "원천별 매핑 규칙" 구역의 *_RULES 딕셔너리만 고치면 된다
# ===================================================================================
import csv
import io
import math
import re
from collections import OrderedDict
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# -----------------------------------------------------------------------------------
# 1. 모델
# -----------------------------------------------------------------------------------
# 중간 타입 종류
BOOLEAN = "BOOLEAN"
TINYINT = "TINYINT"            # -128~127
SMALLINT = "SMALLINT"
INT = "INT"
BIGINT = "BIGINT"
DECIMAL = "DECIMAL"
REAL = "REAL"                  # 4바이트 부동소수
DOUBLE = "DOUBLE"
STRING = "STRING"
BINARY = "BINARY"
DATE = "DATE"
TIME = "TIME"
TIMESTAMP = "TIMESTAMP"        # 타임존 없음
TIMESTAMP_TZ = "TIMESTAMP_TZ"  # 타임존 있음
UUID = "UUID"

MAX_DECIMAL_PRECISION = 38


class Canonical:
    def __init__(self, kind, length=None, precision=None, scale=None, fixed=False, warnings=None):
        self.kind = kind
        self.length = length          # 문자/바이너리 길이 (참고용, Iceberg 는 길이 제약 없음)
        self.precision = precision    # DECIMAL 전체 자릿수
        self.scale = scale            # DECIMAL 소수 자릿수
        self.fixed = fixed            # CHAR 처럼 고정 길이였는지
        self.warnings = list(warnings or [])

    def __repr__(self):
        return f"Canonical({self.describe()})"

    def describe(self) -> str:
        if self.precision is not None:
            return f"{self.kind}({self.precision},{self.scale})"
        if self.length is not None:
            return f"{self.kind}({self.length})"
        return self.kind


class Column:
    def __init__(self, name, source_type, precision=None, scale=None, is_pk=False, is_max=False,
                 nullable=None, comment=None, row_no=None, length=None):
        self.name = name
        self.source_type = source_type   # 메타에 적힌 타입 원문
        self.length = length             # Max Length (문자/바이너리 길이, -1 = MAX)
        self.precision = precision       # 숫자 전체 자릿수 (Max Length 가 비었으면 문자형 길이로도 사용)
        self.scale = scale
        self.is_pk = is_pk
        self.is_max = is_max             # varchar(max) 등
        self.nullable = nullable
        self.comment = comment
        self.row_no = row_no             # 원본 행 번호 (리포트용)


class Table:
    def __init__(self, name, schema=None, columns=None):
        self.name = name
        self.schema = schema
        self.columns = list(columns or [])

    @property
    def pk_columns(self) -> List[Column]:
        return [c for c in self.columns if c.is_pk]


# -----------------------------------------------------------------------------------
# 2. 값/타입 파싱
# -----------------------------------------------------------------------------------
_PAREN = re.compile(r"\(([^()]*)\)")
_INT = re.compile(r"-?\d+")


def is_blank(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):      # pandas 빈 셀(NaN)
        return True
    s = str(v).strip()
    return s == "" or s.lower() in ("nan", "none", "null", "nat")


# Data Type 칸에서만 빈 칸으로 보는 값 (대소문자 무시)
TYPE_BLANK_TEXTS = {"#n/a", "n/a"}


def to_int(value) -> Optional[int]:
    if is_blank(value) or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    s = str(value).strip().replace(",", "")
    m = _INT.fullmatch(s) or _INT.fullmatch(s.split(".")[0])
    return int(m.group()) if m else None


class ParsedType:
    def __init__(self, base, args, is_max, raw):
        self.base = base
        self.args = args
        self.is_max = is_max
        self.raw = raw

    def arg(self, i):
        return self.args[i] if len(self.args) > i else None


def parse_type(raw: str) -> ParsedType:
    """'NUMBER(10,2)' → base NUMBER, args [10,2] / 'TIMESTAMP(6) WITH TIME ZONE' → base 'TIMESTAMP WITH TIME ZONE'."""
    text = (raw or "").strip()
    upper = text.upper()
    groups = _PAREN.findall(upper)
    args = []
    is_max = False
    if groups:
        first = groups[0]
        if "MAX" in first:
            is_max = True
        for part in first.split(","):
            part = part.strip()
            if part == "*":                       # Oracle NUMBER(*,2)
                args.append(None)
                continue
            m = _INT.search(part)
            if m:
                args.append(int(m.group()))
    base = re.sub(r"\s+", " ", _PAREN.sub(" ", upper)).strip()
    return ParsedType(base, args, is_max, text)


# -----------------------------------------------------------------------------------
# 3. 매핑 규칙 생성기
# -----------------------------------------------------------------------------------
class Ctx:
    def __init__(self, base, raw, p, s, is_max, length=None):
        self.base = base
        self.raw = raw
        self.p = p              # precision
        self.s = s              # scale
        self.is_max = is_max
        self.length = length    # 문자/바이너리 길이 (Max Length, 없으면 precision)


Rule = Callable[[Ctx], Canonical]


def make_ctx(col: Column) -> Ctx:
    pt = parse_type(col.source_type)
    if pt.args or pt.is_max:                      # 타입 문자열에 괄호가 있으면 그걸 우선
        p, s = pt.arg(0), pt.arg(1)
        length = p
    else:
        p, s = col.precision, col.scale
        length = col.length
        if length is None and p is not None and p > 0:   # Max Length 가 비었으면 precision 을 길이로
            length = p
    is_max = pt.is_max or col.is_max or (length is not None and length < 0) or (p is not None and p < 0)
    if is_max:
        length = None
        if p is not None and p < 0:
            p = None
    if length == 0:
        length = None
    return Ctx(pt.base, pt.raw, p, s, is_max, length)


def frac_digits(ctx: Ctx) -> Optional[int]:
    """날짜/시간 소수초 자릿수. precision 이 9 초과면(SQL Server sys.columns 의 datetime2 = 27,7) scale 사용."""
    if ctx.p is None or ctx.p > 9:               # Oracle ALL_TAB_COLUMNS: TIMESTAMP(6) → scale=6
        return ctx.s
    return ctx.p


def simple(kind: str, note: Optional[str] = None) -> Rule:
    def _r(ctx):
        return Canonical(kind, warnings=[note] if note else None)
    return _r


def string(fixed: bool = False, note: Optional[str] = None) -> Rule:
    def _r(ctx):
        return Canonical(STRING, length=ctx.length, fixed=fixed, warnings=[note] if note else None)
    return _r


def fixed_len(n: int, note: Optional[str] = None) -> Rule:
    def _r(ctx):
        return Canonical(STRING, length=ctx.length or n, fixed=True, warnings=[note] if note else None)
    return _r


def binary(note: Optional[str] = None) -> Rule:
    def _r(ctx):
        return Canonical(BINARY, length=ctx.length, warnings=[note] if note else None)
    return _r


def decimal(default_p: Optional[int] = None, default_s: Optional[int] = None,
            fixed_p: Optional[int] = None, fixed_s: Optional[int] = None) -> Rule:
    """DECIMAL(p,s). p 가 없으면 default, default 도 없으면 경고 후 (38,10)."""
    def _r(ctx):
        c = Canonical(DECIMAL)
        p = fixed_p if fixed_p is not None else ctx.p
        s = fixed_s if fixed_s is not None else ctx.s
        if p is None:
            if default_p is not None:
                p = default_p
                s = default_s if s is None else s
            else:
                s = 10 if s is None else s
                p = 38
                c.warnings.append(f"precision 없음('{ctx.raw}') → DECIMAL(38,{s}) 로 가정, 원천 확인 필요")
        if s is None:
            s = 0
        if s < 0:
            c.warnings.append(f"음수 scale({s}) → scale 0 으로 변환, 값 범위 확인 필요")
            p, s = p - s, 0
        if p > MAX_DECIMAL_PRECISION:
            c.warnings.append(f"precision {p} > 38 → 38 로 축소, 값 손실 가능")
            s = max(0, s - (p - MAX_DECIMAL_PRECISION))
            p = MAX_DECIMAL_PRECISION
        if s > p:
            c.warnings.append(f"scale({s}) > precision({p}) → precision 을 {s} 로 맞춤")
            p = min(s, MAX_DECIMAL_PRECISION)
            s = min(s, p)
        c.precision, c.scale = p, s
        return c
    return _r


def float_by_bits(single_max_bits: int = 24) -> Rule:
    """FLOAT(n): n<=24 이면 REAL, 그 이상(또는 미지정)이면 DOUBLE."""
    def _r(ctx):
        if ctx.p is not None and ctx.p <= single_max_bits:
            return Canonical(REAL)
        return Canonical(DOUBLE)
    return _r


def timestamp_rule(kind: str = TIMESTAMP, note: Optional[str] = None) -> Rule:
    def _r(ctx):
        c = Canonical(kind, warnings=[note] if note else None)
        fd = frac_digits(ctx)
        if fd is not None and fd > 6:
            c.warnings.append(f"소수초 {fd}자리 → Iceberg 는 마이크로초(6자리)까지 보존, 나머지 절삭")
        return c
    return _r


# -----------------------------------------------------------------------------------
# 4. 원천별 매핑 규칙  (키: 대문자 타입명, 괄호 제외)
# -----------------------------------------------------------------------------------
MSSQL_RULES = {
    "BIT": simple(BOOLEAN),
    "TINYINT": simple(SMALLINT),                  # SQL Server tinyint 는 0~255
    "SMALLINT": simple(SMALLINT),
    "INT": simple(INT),
    "BIGINT": simple(BIGINT),
    "DECIMAL": decimal(default_p=18, default_s=0),
    "NUMERIC": decimal(default_p=18, default_s=0),
    "MONEY": decimal(fixed_p=19, fixed_s=4),
    "SMALLMONEY": decimal(fixed_p=10, fixed_s=4),
    "FLOAT": float_by_bits(),
    "REAL": simple(REAL),
    "DATE": simple(DATE),
    "TIME": timestamp_rule(TIME),
    "DATETIME": simple(TIMESTAMP),
    "DATETIME2": timestamp_rule(),
    "SMALLDATETIME": simple(TIMESTAMP),
    "DATETIMEOFFSET": timestamp_rule(TIMESTAMP_TZ),
    "CHAR": string(fixed=True),
    "NCHAR": string(fixed=True),
    "VARCHAR": string(),
    "NVARCHAR": string(),
    "TEXT": string(),
    "NTEXT": string(),
    "SYSNAME": string(),
    "XML": string(note="XML → 문자열로 적재"),
    "UNIQUEIDENTIFIER": string(),
    "BINARY": binary(),
    "VARBINARY": binary(),
    "IMAGE": binary(),
    "ROWVERSION": binary(note="rowversion 은 날짜가 아닌 8바이트 버전 값 → BINARY"),
    "TIMESTAMP": binary(note="SQL Server timestamp 는 rowversion(8바이트 버전 값) → BINARY"),
    "SQL_VARIANT": string(note="sql_variant → 문자열로 적재, 원천 값 형태 확인 필요"),
    "HIERARCHYID": binary(note="hierarchyid → BINARY, 필요 시 ToString() 으로 추출 검토"),
    "GEOGRAPHY": binary(note="geography → BINARY(WKB), 필요 시 WKT 문자열 추출 검토"),
    "GEOMETRY": binary(note="geometry → BINARY(WKB), 필요 시 WKT 문자열 추출 검토"),
}
MSSQL_ALIASES = {
    "INTEGER": "INT", "DEC": "DECIMAL", "DOUBLE PRECISION": "FLOAT", "CHARACTER": "CHAR",
    "CHARACTER VARYING": "VARCHAR", "NATIONAL CHAR": "NCHAR", "NATIONAL CHARACTER": "NCHAR",
    "NATIONAL CHARACTER VARYING": "NVARCHAR", "NATIONAL CHAR VARYING": "NVARCHAR",
    "BINARY VARYING": "VARBINARY",
}

ADF_RULES = {
    "BOOLEAN": simple(BOOLEAN),
    "BYTE": simple(SMALLINT),
    "SBYTE": simple(TINYINT),
    "INT16": simple(SMALLINT),
    "UINT16": simple(INT),
    "INT32": simple(INT),
    "UINT32": simple(BIGINT),
    "INT64": simple(BIGINT),
    "UINT64": decimal(fixed_p=20, fixed_s=0),
    "SINGLE": simple(REAL),
    "DOUBLE": simple(DOUBLE),
    "DECIMAL": decimal(),
    "STRING": string(),
    "CHAR[]": string(),
    "GUID": string(),
    "BYTE[]": binary(),
    "DATE": simple(DATE),
    "DATETIME": simple(TIMESTAMP),
    "DATETIMEOFFSET": simple(TIMESTAMP_TZ),
    "TIMESPAN": string(note="TimeSpan → 원천이 time 인지 interval 인지 확인 필요, 임시로 문자열"),
}
ADF_ALIASES = {
    "BOOL": "BOOLEAN", "SYSTEM.STRING": "STRING", "SYSTEM.INT32": "INT32", "SYSTEM.INT64": "INT64",
    "SYSTEM.DECIMAL": "DECIMAL", "SYSTEM.DATETIME": "DATETIME", "SYSTEM.BOOLEAN": "BOOLEAN",
    "SYSTEM.DOUBLE": "DOUBLE", "SYSTEM.GUID": "GUID",
}

ORACLE_RULES = {
    "NUMBER": decimal(),                          # precision 없으면 DECIMAL(38,10) + 경고
    "INTEGER": decimal(fixed_p=38, fixed_s=0),    # Oracle INTEGER = NUMBER(38)
    "FLOAT": simple(DOUBLE, note="Oracle FLOAT 는 10진 NUMBER 계열 → DOUBLE 로 변환, 정밀도 확인 필요"),
    "BINARY_FLOAT": simple(REAL),
    "BINARY_DOUBLE": simple(DOUBLE),
    "DATE": simple(TIMESTAMP, note="Oracle DATE 는 시분초 포함 → TIMESTAMP"),
    "TIMESTAMP": timestamp_rule(),
    "TIMESTAMP WITH TIME ZONE": timestamp_rule(TIMESTAMP_TZ),
    "TIMESTAMP WITH LOCAL TIME ZONE": timestamp_rule(
        TIMESTAMP_TZ, note="WITH LOCAL TIME ZONE → 세션 타임존 기준 추출, 추출 시 타임존 고정 필요"),
    "INTERVAL YEAR TO MONTH": string(note="INTERVAL → 문자열로 적재"),
    "INTERVAL DAY TO SECOND": string(note="INTERVAL → 문자열로 적재"),
    "CHAR": string(fixed=True),
    "NCHAR": string(fixed=True),
    "VARCHAR2": string(),
    "NVARCHAR2": string(),
    "VARCHAR": string(),
    "LONG": string(note="LONG 은 추출 제약이 많음(테이블당 1컬럼, 일부 함수 불가) 확인 필요"),
    "CLOB": string(),
    "NCLOB": string(),
    "RAW": binary(),
    "LONG RAW": binary(),
    "BLOB": binary(),
    "BFILE": string(note="BFILE 은 DB 밖 파일 포인터 → 내용 추출 방식 별도 검토"),
    "ROWID": string(),
    "UROWID": string(),
    "XMLTYPE": string(note="XMLTYPE → 문자열(getClobVal)로 적재"),
    "SYS.XMLTYPE": string(note="XMLTYPE → 문자열(getClobVal)로 적재"),
}
ORACLE_ALIASES = {
    "INT": "INTEGER", "SMALLINT": "INTEGER", "DECIMAL": "NUMBER", "NUMERIC": "NUMBER", "DEC": "NUMBER",
    "REAL": "FLOAT", "DOUBLE PRECISION": "FLOAT", "CHARACTER": "CHAR",
}

DB2_RULES = {
    "BOOLEAN": simple(BOOLEAN),
    "SMALLINT": simple(SMALLINT),
    "INTEGER": simple(INT),
    "BIGINT": simple(BIGINT),
    "DECIMAL": decimal(default_p=5, default_s=0),      # Db2 기본 DECIMAL = (5,0)
    "DECFLOAT": simple(DOUBLE, note="DECFLOAT → DOUBLE(정밀도 손실 가능). 금액이면 DECIMAL(31,x) 명시 검토"),
    "REAL": simple(REAL),
    "DOUBLE": simple(DOUBLE),
    "FLOAT": simple(DOUBLE),
    "CHAR": string(fixed=True),
    "VARCHAR": string(),
    "LONG VARCHAR": string(),
    "CLOB": string(),
    "GRAPHIC": string(fixed=True),
    "VARGRAPHIC": string(),
    "LONG VARGRAPHIC": string(),
    "DBCLOB": string(),
    "CHAR FOR BIT DATA": binary(),
    "VARCHAR FOR BIT DATA": binary(),
    "BINARY": binary(),
    "VARBINARY": binary(),
    "BLOB": binary(),
    "DATE": simple(DATE),
    "TIME": simple(TIME),
    "TIMESTAMP": timestamp_rule(),
    "XML": string(note="XML → 문자열(XMLSERIALIZE)로 적재"),
}
DB2_ALIASES = {
    "INT": "INTEGER", "DEC": "DECIMAL", "NUMERIC": "DECIMAL", "NUM": "DECIMAL",
    "DOUBLE PRECISION": "DOUBLE", "CHARACTER": "CHAR", "CHARACTER VARYING": "VARCHAR",
    "CHAR VARYING": "VARCHAR", "CHARACTER LARGE OBJECT": "CLOB", "BINARY LARGE OBJECT": "BLOB",
    "CHARACTER FOR BIT DATA": "CHAR FOR BIT DATA", "BOOL": "BOOLEAN",
}


def _mysql_bit(ctx):
    if ctx.p in (None, 1):
        return Canonical(BOOLEAN)
    return Canonical(BIGINT, warnings=[f"BIT({ctx.p}) → BIGINT(비트값 정수) 로 변환"])


def _mysql_tinyint(ctx):
    c = Canonical(SMALLINT)
    if ctx.p == 1:
        c.warnings.append("TINYINT(1) 은 보통 boolean 용도 → 필요 시 BOOLEAN 으로 변경 검토")
    return c


MYSQL_RULES = {
    "BIT": _mysql_bit,
    "BOOL": simple(BOOLEAN),
    "TINYINT": _mysql_tinyint,
    "TINYINT UNSIGNED": simple(SMALLINT),
    "SMALLINT": simple(SMALLINT),
    "SMALLINT UNSIGNED": simple(INT),
    "MEDIUMINT": simple(INT),
    "MEDIUMINT UNSIGNED": simple(INT),
    "INT": simple(INT),
    "INT UNSIGNED": simple(BIGINT),
    "BIGINT": simple(BIGINT),
    "BIGINT UNSIGNED": decimal(fixed_p=20, fixed_s=0),
    "DECIMAL": decimal(default_p=10, default_s=0),
    "DECIMAL UNSIGNED": decimal(default_p=10, default_s=0),
    "FLOAT": float_by_bits(),
    "DOUBLE": simple(DOUBLE),
    "DATE": simple(DATE),
    "TIME": simple(TIME, note="MySQL TIME 은 -838:59:59~838:59:59 범위 → 24시간 초과 값 확인 필요"),
    "DATETIME": simple(TIMESTAMP),
    "TIMESTAMP": simple(TIMESTAMP, note="MySQL TIMESTAMP 는 세션 타임존 변환 → 추출 타임존 고정 필요"),
    "YEAR": simple(SMALLINT),
    "CHAR": string(fixed=True),
    "VARCHAR": string(),
    "TINYTEXT": string(),
    "TEXT": string(),
    "MEDIUMTEXT": string(),
    "LONGTEXT": string(),
    "ENUM": string(),
    "SET": string(),
    "JSON": string(note="JSON → 문자열로 적재"),
    "BINARY": binary(),
    "VARBINARY": binary(),
    "TINYBLOB": binary(),
    "BLOB": binary(),
    "MEDIUMBLOB": binary(),
    "LONGBLOB": binary(),
    "GEOMETRY": binary(note="공간 타입 → BINARY(WKB)"),
}
MYSQL_ALIASES = {
    "BOOLEAN": "BOOL", "INTEGER": "INT", "INTEGER UNSIGNED": "INT UNSIGNED", "DEC": "DECIMAL",
    "NUMERIC": "DECIMAL", "FIXED": "DECIMAL", "REAL": "DOUBLE", "DOUBLE PRECISION": "DOUBLE",
    "POINT": "GEOMETRY", "LINESTRING": "GEOMETRY", "POLYGON": "GEOMETRY",
}

_SAP_DECFLOAT = simple(DOUBLE, note="DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능")


def _sap_decimal(ctx):
    """SAP DEC/CURR/QUAN: 자릿수는 보통 Max Length(DD03L-LENG), 소수 자릿수는 Scale(DECIMALS)."""
    p = ctx.p if ctx.p else ctx.length
    return decimal()(Ctx(ctx.base, ctx.raw, p, ctx.s, ctx.is_max, ctx.length))
SAP_ABAP_RULES = {
    # landing zone 은 원천 그대로가 목적 → DATS/TIMS/NUMC 는 문자열 ('00000000', 앞자리 0 보존)
    "CHAR": string(fixed=True),
    "NUMC": string(fixed=True, note="NUMC 는 앞자리 0 을 보존해야 하므로 문자열"),
    "DATS": fixed_len(8),
    "TIMS": fixed_len(6),
    "ACCP": fixed_len(6),
    "CLNT": fixed_len(3),
    "LANG": fixed_len(1),
    "CUKY": fixed_len(5),
    "UNIT": string(fixed=True),
    "SSTRING": string(),
    "STRING": string(),
    "LCHR": string(),
    "DEC": _sap_decimal,
    "CURR": _sap_decimal,
    "QUAN": _sap_decimal,
    "INT1": simple(SMALLINT),
    "INT2": simple(SMALLINT),
    "INT4": simple(INT),
    "INT8": simple(BIGINT),
    "PREC": simple(SMALLINT),
    "FLTP": simple(DOUBLE),
    "D16D": _SAP_DECFLOAT, "D34D": _SAP_DECFLOAT,
    "DF16_DEC": _SAP_DECFLOAT, "DF34_DEC": _SAP_DECFLOAT,
    "DF16_RAW": _SAP_DECFLOAT, "DF34_RAW": _SAP_DECFLOAT,
    "DATN": simple(DATE),
    "TIMN": simple(TIME),
    "UTCL": simple(TIMESTAMP),
    "RAW": binary(),
    "LRAW": binary(),
    "RAWSTRING": binary(),
    "GEOM_EWKB": binary(),
}
SAP_ABAP_ALIASES = {"C": "CHAR", "N": "NUMC", "D": "DATS", "T": "TIMS", "P": "DEC", "I": "INT4",
                    "F": "FLTP", "X": "RAW"}


def _veeva_number(ctx):
    if ctx.p is None:
        return Canonical(DOUBLE, warnings=["Number 자릿수 정보 없음 → DOUBLE, 필드 설정 확인 필요"])
    return decimal()(ctx)


VEEVA_RULES = {
    "STRING": string(),
    "TEXT": string(),
    "LONGTEXT": string(),
    "RICHTEXT": string(),
    "PICKLIST": string(note="Picklist 는 값 이름 문자열, 다중 선택이면 콤마 구분"),
    "OBJECT": string(note="Object 참조 → 참조 레코드 ID 문자열"),
    "PARENT_REFERENCE": string(),
    "LOOKUP": string(),
    "ID": string(),
    "ID_STRING": string(),
    "COMPONENT": string(),
    "LINK": string(),
    "FORMULA": string(note="Formula 결과 타입 확인 필요, 임시로 문자열"),
    "NUMBER": _veeva_number,
    "CURRENCY": decimal(default_p=38, default_s=6),
    "PERCENT": decimal(default_p=38, default_s=6),
    "BOOLEAN": simple(BOOLEAN),
    "YESNO": simple(BOOLEAN),
    "DATE": simple(DATE),
    "DATETIME": simple(TIMESTAMP_TZ, note="Vault DateTime 은 UTC 기준"),
}
VEEVA_ALIASES = {"YES/NO": "YESNO", "YES_NO": "YESNO", "LONG TEXT": "LONGTEXT",
                 "RICH TEXT": "RICHTEXT", "DATE TIME": "DATETIME"}

def decimal_len(default_p: Optional[int] = None, default_s: Optional[int] = None) -> Rule:
    """솔루션 메타처럼 자릿수가 Precision 대신 Max Length 에 들어오는 소수형용."""
    def _r(ctx):
        p = ctx.p if ctx.p else ctx.length
        return decimal(default_p, default_s)(Ctx(ctx.base, ctx.raw, p, ctx.s, ctx.is_max, ctx.length))
    return _r


# IBM Maximo 속성 타입 (MAXATTRIBUTE.MAXTYPE). 길이·자릿수는 Max Length(LENGTH), 소수 자릿수는 Scale(SCALE)
MAXIMO_RULES = {
    "ALN": string(),
    "UPPER": string(note="UPPER: Maximo 가 대문자로 저장하는 문자열"),
    "LOWER": string(note="LOWER: Maximo 가 소문자로 저장하는 문자열"),
    "LONGALN": string(),
    "GL": string(note="GL: 총계정원장 계정 문자열 (구분자 포함)"),
    "CLOB": string(),
    "DATE": simple(DATE),
    "DATETIME": simple(TIMESTAMP),
    "TIME": simple(TIME),
    "INTEGER": simple(INT),
    "SMALLINT": simple(SMALLINT),
    "BIGINT": simple(BIGINT),
    "DECIMAL": decimal_len(),
    "AMOUNT": decimal_len(default_p=10, default_s=2),
    "FLOAT": simple(DOUBLE),
    "DURATION": simple(DOUBLE, note="DURATION: 시간 단위 소수로 저장 (1.5 = 1시간 30분)"),
    "YORN": simple(SMALLINT, note="YORN: 1 = 예, 0 = 아니요 (DB 에 숫자로 저장)"),
    "BLOB": binary(),
    "CRYPTO": binary(note="CRYPTO: Maximo 암호화 값 (복호화 불가 상태로 적재)"),
    "CRYPTOX": binary(note="CRYPTOX: 단방향 암호화 값"),
}
MAXIMO_ALIASES = {"YN": "YORN", "NUMERIC": "DECIMAL", "INT": "INTEGER"}


def _sf_number(default_p=18, default_s=0):
    """Salesforce Number/Currency/Percent.
    화면 표기 'Number(16, 2)' 는 정수부 16자리 + 소수부 2자리 → decimal(18,2).
    Precision/Scale 칸(describe API)은 전체 자릿수 → 그대로 사용."""
    def _r(ctx):
        p, s = ctx.p, ctx.s
        if "(" in (ctx.raw or "") and p is not None:
            p = p + (s or 0)
        if p is None and ctx.length:
            p = ctx.length
        return decimal(default_p, default_s)(Ctx(ctx.base, ctx.raw, p, s, ctx.is_max, ctx.length))
    return _r


# Salesforce 필드 타입 — 설정 화면 표기(Text, Picklist ...)와 API(describe) 표기(string, reference ...) 모두
SALESFORCE_RULES = {
    "TEXT": string(),
    "TEXT AREA": string(),
    "TEXT AREA LONG": string(),
    "TEXT AREA RICH": string(note="Rich Text 는 HTML 문자열"),
    "TEXT ENCRYPTED": string(note="암호화 텍스트: API 권한에 따라 마스킹된 값으로 추출될 수 있음"),
    "EMAIL": string(),
    "PHONE": string(),
    "URL": string(),
    # 'Picklist (Multi-Select)' 는 괄호가 타입 일부라 원문(raw)으로 구분
    "PICKLIST": lambda ctx: string(note="다중 선택 Picklist 는 ';' 로 구분된 문자열"
                                   if "MULTI" in (ctx.raw or "").upper() else None)(ctx),
    "PICKLIST MULTI-SELECT": string(note="다중 선택 Picklist 는 ';' 로 구분된 문자열"),
    "LOOKUP RELATIONSHIP": string(note="참조 레코드 ID (18자리)"),
    "MASTER-DETAIL RELATIONSHIP": string(note="참조 레코드 ID (18자리)"),
    "EXTERNAL LOOKUP RELATIONSHIP": string(),
    "HIERARCHY": string(note="참조 레코드 ID (18자리)"),
    "ID": string(note="Salesforce 레코드 ID (18자리)"),
    "AUTO NUMBER": string(),
    "FORMULA": string(note="Formula 결과 타입 확인 필요, 임시로 문자열"),
    "ROLL-UP SUMMARY": _sf_number(),
    "NUMBER": _sf_number(),
    "CURRENCY": _sf_number(18, 2),
    "PERCENT": _sf_number(18, 2),
    "CHECKBOX": simple(BOOLEAN),
    "DATE": simple(DATE),
    "DATE/TIME": simple(TIMESTAMP_TZ, note="Salesforce 날짜/시간은 UTC"),
    "TIME": simple(TIME),
    "GEOLOCATION": string(note="위치(위도/경도) 복합 필드 → 문자열, 필요 시 __Latitude__s/__Longitude__s 로 분리"),
    "ADDRESS": string(note="주소 복합 필드 → 문자열(JSON)"),
    "INT": simple(INT),
    "LONG": simple(BIGINT),
    "BASE64": binary(),
    "ANYTYPE": string(note="anyType: 값 형식 확인 필요"),
}
SALESFORCE_ALIASES = {
    # API(describe) 표기
    "STRING": "TEXT", "TEXTAREA": "TEXT AREA", "ENCRYPTEDSTRING": "TEXT ENCRYPTED",
    "MULTIPICKLIST": "PICKLIST MULTI-SELECT", "COMBOBOX": "PICKLIST", "REFERENCE": "LOOKUP RELATIONSHIP",
    "BOOLEAN": "CHECKBOX", "DOUBLE": "NUMBER", "DATETIME": "DATE/TIME", "LOCATION": "GEOLOCATION",
    # 화면 표기 변형
    "TEXT AREA (LONG)": "TEXT AREA LONG", "LONG TEXT AREA": "TEXT AREA LONG", "TEXT AREA (RICH)": "TEXT AREA RICH",
    "RICH TEXT AREA": "TEXT AREA RICH", "TEXT (ENCRYPTED)": "TEXT ENCRYPTED", "PICKLIST (MULTI-SELECT)":
    "PICKLIST MULTI-SELECT", "LOOKUP": "LOOKUP RELATIONSHIP", "MASTER-DETAIL": "MASTER-DETAIL RELATIONSHIP",
    "DATE TIME": "DATE/TIME", "DATETIME (UTC)": "DATE/TIME", "ROLLUP SUMMARY": "ROLL-UP SUMMARY",
    "AUTONUMBER": "AUTO NUMBER",
}


# 원천 이름 → (설명, 규칙, 별칭, 원천 DDL 실행 가능 여부)
SOURCES = OrderedDict([
    ("mssql", ("MS SQL Server 2012~2019", MSSQL_RULES, MSSQL_ALIASES, True)),
    ("oracle", ("Oracle 10g/11g/12c+", ORACLE_RULES, ORACLE_ALIASES, True)),
    ("db2", ("IBM Db2 LUW 11.x", DB2_RULES, DB2_ALIASES, True)),
    ("mysql", ("MySQL 5.7/8.x, MariaDB", MYSQL_RULES, MYSQL_ALIASES, True)),
    ("sap_abap", ("SAP ABAP Dictionary (CHAR, NUMC, DATS, CURR ...)", SAP_ABAP_RULES, SAP_ABAP_ALIASES, False)),
    ("veeva", ("Veeva Vault 필드 타입", VEEVA_RULES, VEEVA_ALIASES, False)),
    ("maximo", ("IBM Maximo 속성 타입 (ALN, UPPER, YORN, AMOUNT ...)", MAXIMO_RULES, MAXIMO_ALIASES, False)),
    ("salesforce", ("Salesforce 필드 타입 (Text, Picklist, Lookup ...)", SALESFORCE_RULES, SALESFORCE_ALIASES,
                    False)),
    ("adf", ("Azure Data Factory interim 타입 (Int32, String ...)", ADF_RULES, ADF_ALIASES, False)),
])

SOURCE_ALIASES = {
    "sqlserver": "mssql", "sql_server": "mssql", "ms-sql": "mssql", "ora": "oracle",
    "ibm_db2": "db2", "db2luw": "db2", "mariadb": "mysql", "sap": "sap_abap", "abap": "sap_abap",
    "veeva_vault": "veeva", "vault": "veeva",
}


def resolve_source(name: str) -> str:
    key = (name or "").strip().lower()
    key = SOURCE_ALIASES.get(key, key)
    if key not in SOURCES:
        raise ValueError(f"지원하지 않는 원천 '{name}'. 가능: {', '.join(SOURCES)}")
    return key


def to_canonical(col: Column, source: str) -> Canonical:
    src = resolve_source(source)
    _, rules, aliases, _ = SOURCES[src]
    ctx = make_ctx(col)
    rule = rules.get(aliases.get(ctx.base, ctx.base))
    if rule is None:
        return Canonical(STRING, warnings=[f"[{src}] 매핑 없는 타입 '{col.source_type}' → STRING 으로 임시 처리"])
    return rule(ctx)


# -----------------------------------------------------------------------------------
# 5. 입력 행 → Table 목록
# -----------------------------------------------------------------------------------
# 논리 필드 → 헤더 후보 (공백/대소문자/밑줄/하이픈 무시)
HEADER_ALIASES = OrderedDict([
    # 기본 헤더: Schema, Table, Column, Data Type, Max Length, Precision, Scale, PK(Y/N), Nullable(Y/N)
    ("schema", ["Schema", "스키마", "스키마명", "schema_name", "owner", "table_schema"]),
    ("table", ["Table", "table_name", "tablename", "tbl_name"]),
    ("column", ["Column", "column_name", "columnname", "col_name"]),
    ("type", ["Data Type", "type", "data_type", "column_type"]),
    ("length", ["Max Length", "max_length", "length", "data_length", "char_length",
                "character_maximum_length"]),
    ("precision", ["Precision", "정밀도", "자릿수", "data_precision", "numeric_precision"]),
    ("scale", ["Scale", "소수점", "소수자릿수", "data_scale", "numeric_scale"]),
    ("pk", ["PK(Y/N)", "pk여부", "pk", "pk_yn", "primary_key", "is_pk", "기본키"]),
    ("nullable", ["Nullable(Y/N)", "null여부", "nullable", "null_yn", "is_nullable", "null허용"]),
])
REQUIRED_FIELDS = ("table", "column", "type")

_TRUE = {"Y", "YES", "TRUE", "1", "O", "PK", "V", "√", "✓", "✔", "●", "T"}
_FALSE = {"N", "NO", "FALSE", "0", "X", "F"}


def _norm(s) -> str:
    return re.sub(r"[\s_\-]", "", str(s or "")).lower()


def _truthy(v) -> Optional[bool]:
    if is_blank(v):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().upper()
    if s.endswith(".0"):
        s = s[:-2]
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    return None


def resolve_headers(headers: Iterable, overrides: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """실제 헤더 목록에서 논리 필드별 헤더 이름을 찾는다. 반환: {논리필드: 실제헤더}"""
    headers = [h for h in headers]
    normed = {_norm(h): h for h in headers}
    overrides = overrides or {}
    found = {}
    for field, aliases in HEADER_ALIASES.items():
        cands = [overrides[field]] if overrides.get(field) else aliases
        for cand in cands:
            if _norm(cand) in normed:
                found[field] = normed[_norm(cand)]
                break
    missing = [f for f in REQUIRED_FIELDS if f not in found]
    if missing:
        raise ValueError(f"필수 헤더를 못 찾음: {missing}. 실제 헤더: {headers}. 헤더 매핑(JSON)으로 지정하세요.")
    return found


class Issue:
    """DDL 에서 빠진 행/컬럼/테이블 (리포트용)."""

    def __init__(self, row_no, table, column, source_type, reason):
        self.row_no, self.table, self.column, self.source_type, self.reason = row_no, table, column, source_type, reason


def rows_to_tables_ex(rows: List[dict], header_overrides: Optional[Dict[str, str]] = None,
                      only_tables: Optional[List[str]] = None, first_row_no: int = 2,
                      fill_down_table: bool = False) -> Tuple[List[Table], List[Issue]]:
    """행(dict) 목록 → (Table 목록, 제외 내역).

    규칙
    - Table, Column 이 비어 있는 행은 제외
    - Data Type 이 비어 있는 컬럼은 DDL 에서 제외
    - 컬럼이 하나도 남지 않은 테이블은 제외
    - fill_down_table=True 면 Table 이 빈 행은 윗 행의 Schema/Table 을 이어 쓴다 (병합 셀 엑셀용)
    """
    if not rows:
        return [], []
    all_headers = []
    for r in rows:
        for k in r.keys():
            if k not in all_headers:
                all_headers.append(k)
    hmap = resolve_headers(all_headers, header_overrides)

    def get(row, field):
        h = hmap.get(field)
        if h is None:
            return None
        v = row.get(h)
        if is_blank(v):
            return None
        return v.strip() if isinstance(v, str) else v

    only = {t.upper() for t in only_tables} if only_tables else None
    tables = OrderedDict()
    issues = []
    last_table, last_schema = None, None
    for i, row in enumerate(rows):
        row_no = first_row_no + i
        if all(is_blank(v) for v in row.values()):
            continue
        tname, schema = get(row, "table"), get(row, "schema")
        if tname is None and fill_down_table:
            tname, schema = last_table, (schema if schema is not None else last_schema)
        cname, ctype = get(row, "column"), get(row, "type")
        if ctype is not None and str(ctype).strip().lower() in TYPE_BLANK_TEXTS:     # Data Type 이 #N/A → 빈 칸
            ctype = None
        if tname is None or cname is None:
            issues.append(Issue(row_no, "" if tname is None else str(tname), "" if cname is None else str(cname),
                                "" if ctype is None else str(ctype),
                                "Table 없음 → 행 제외" if tname is None else "Column 없음 → 행 제외"))
            continue
        tname = str(tname).strip()
        schema = None if schema is None else str(schema).strip()
        last_table, last_schema = tname, schema
        if only and tname.upper() not in only:
            continue
        key = (schema, tname)
        if key not in tables:
            tables[key] = Table(tname, schema)
        if ctype is None:
            issues.append(Issue(row_no, tname, str(cname).strip(), "", "Data Type 없음 → DDL 에서 제외"))
            continue
        len_raw = get(row, "length")
        prec_raw = get(row, "precision")
        is_max = any(isinstance(v, str) and v.strip().upper() == "MAX" for v in (len_raw, prec_raw))
        tables[key].columns.append(Column(
            name=str(cname).strip(),
            source_type=str(ctype).strip(),
            length=None if is_max else to_int(len_raw),
            precision=None if (is_max and isinstance(prec_raw, str)) else to_int(prec_raw),
            scale=to_int(get(row, "scale")),
            is_pk=bool(_truthy(get(row, "pk"))),
            is_max=is_max,
            nullable=_truthy(get(row, "nullable")),
            row_no=row_no,
        ))
    result = []
    for t in tables.values():
        if t.columns:
            result.append(t)
        else:
            issues.append(Issue("", t.name, "", "", "Data Type 이 있는 컬럼이 없음 → 테이블 제외"))
    return result, issues


def rows_to_tables(rows: List[dict], header_overrides: Optional[Dict[str, str]] = None,
                   only_tables: Optional[List[str]] = None, first_row_no: int = 2,
                   fill_down_table: bool = False) -> List[Table]:
    return rows_to_tables_ex(rows, header_overrides, only_tables, first_row_no, fill_down_table)[0]


def parse_table_text(text: str) -> List[dict]:
    """CSV/TSV/마크다운 표 텍스트 → 행(dict) 목록 (Langflow 가 엑셀을 텍스트로 넘겨줄 때 대비)."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    if sum(1 for ln in lines if ln.strip().startswith("|")) >= 2:           # 마크다운 표
        table_lines = [ln.strip() for ln in lines if ln.strip().startswith("|")]
        cells = []
        for ln in table_lines:
            parts = [p.strip() for p in ln.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", p) for p in parts if p):
                continue
            cells.append(parts)
    else:
        sample = "\n".join(lines[:20])
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delim = dialect.delimiter
        except csv.Error:
            delim = "\t" if "\t" in lines[0] else ","
        cells = [r for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)]
    header = [h.strip() for h in cells[0]]
    rows = []
    for r in cells[1:]:
        r = list(r) + [""] * (len(header) - len(r))
        rows.append({header[i]: r[i] for i in range(len(header))})
    return rows


# -----------------------------------------------------------------------------------
# 6. 이름/따옴표
# -----------------------------------------------------------------------------------
_SIMPLE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def quote_ident(name: str, open_q: str = '"', close_q: Optional[str] = None, reserved: Iterable[str] = ()) -> str:
    close_q = close_q or open_q
    if _SIMPLE_IDENT.match(name) and name.upper() not in reserved:
        return name
    return f"{open_q}{name.replace(close_q, close_q * 2)}{close_q}"


def sql_str(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def has_special(name: str) -> bool:
    return not _SIMPLE_IDENT.match(name)


def sanitize_name(name: str) -> str:
    """영문/숫자/_ 외 문자는 _ 로 (예: SAP '/BIC/AZTEST' → '_BIC_AZTEST')."""
    s = re.sub(r"[^A-Za-z0-9_]", "_", name)
    return "_" + s if s and s[0].isdigit() else s


# -----------------------------------------------------------------------------------
# 7. 1단계: 원천 기준 DDL
# -----------------------------------------------------------------------------------
_NO_PARAMS = {
    "TEXT", "NTEXT", "IMAGE", "XML", "SYSNAME", "UNIQUEIDENTIFIER", "ROWVERSION", "SQL_VARIANT",
    "HIERARCHYID", "GEOGRAPHY", "GEOMETRY", "MONEY", "SMALLMONEY", "INT", "INTEGER", "BIGINT",
    "SMALLINT", "TINYINT", "BIT", "REAL", "DATE", "DATETIME", "SMALLDATETIME",
    "CLOB", "NCLOB", "BLOB", "DBCLOB", "LONG", "LONG RAW", "LONG VARCHAR", "LONG VARGRAPHIC",
    "BFILE", "ROWID", "XMLTYPE", "BINARY_FLOAT", "BINARY_DOUBLE",
    "TINYTEXT", "MEDIUMTEXT", "LONGTEXT", "TINYBLOB", "MEDIUMBLOB", "LONGBLOB", "JSON",
    "BOOLEAN", "BOOL", "DOUBLE", "YEAR",
    "INT1", "INT2", "INT4", "INT8", "FLTP", "STRING", "RAWSTRING", "DATN", "TIMN", "UTCL",
    "DATS", "TIMS", "CLNT", "LANG", "CUKY", "ACCP",
}
_TEMPORAL = {"TIME", "TIMESTAMP", "DATETIME2", "DATETIMEOFFSET",
             "TIMESTAMP WITH TIME ZONE", "TIMESTAMP WITH LOCAL TIME ZONE"}
_SOURCE_QUOTES = {"mssql": ("[", "]"), "mysql": ("`", "`")}
_SOURCE_RESERVED = {
    "ADD", "ALL", "ALTER", "AND", "AS", "ASC", "BETWEEN", "BY", "CASE", "CHECK", "COLUMN", "COMMENT",
    "CREATE", "CURRENT", "DATE", "DEFAULT", "DELETE", "DESC", "DISTINCT", "DROP", "ELSE", "END",
    "EXISTS", "FILE", "FOR", "FROM", "FUNCTION", "GROUP", "HAVING", "IN", "INDEX", "INSERT", "INTO",
    "IS", "KEY", "LEVEL", "LIKE", "MODE", "NOT", "NULL", "NUMBER", "OF", "ON", "OPTION", "OR", "ORDER",
    "PRIMARY", "RANGE", "ROW", "ROWS", "SELECT", "SESSION", "SET", "SIZE", "TABLE", "THEN", "TO",
    "TRIGGER", "UNION", "UNIQUE", "UPDATE", "USER", "VALUES", "VIEW", "WHEN", "WHERE", "WITH",
}


def render_source_type(col: Column, canon: Canonical, source: str) -> str:
    pt = parse_type(col.source_type)
    if pt.args or pt.is_max:
        return col.source_type.strip()             # 괄호까지 적혀 있으면 그대로
    base = pt.base
    if base in _TEMPORAL:
        if source == "mssql" and base == "TIMESTAMP":  # SQL Server timestamp = rowversion
            return base
        p, s = col.precision, col.scale
        fd = s if (p is None or p > 9) else p
        if fd is None or base.startswith("TIMESTAMP WITH"):
            return base
        return f"{base}({fd})"
    if base in _NO_PARAMS:
        return base
    if canon.kind in (STRING, BINARY):
        if col.is_max or any(v is not None and v < 0 for v in (col.length, col.precision)):
            return f"{base}(MAX)" if source == "mssql" else base
        return f"{base}({canon.length})" if canon.length else base
    if source == "oracle" and base == "NUMBER" and not col.precision:
        return base                                # Oracle NUMBER 의 DATA_LENGTH(22)는 바이트 수, 자릿수 아님
    if canon.kind == DECIMAL and (col.precision or col.length):
        p = col.precision or col.length            # SAP DEC/CURR/QUAN 은 자릿수가 Max Length 에 있음
        if col.scale is not None:
            return f"{base}({p},{col.scale})"
        return f"{base}({p})"
    return base


def render_source_table(table: Table, canons: List[Canonical], source: str) -> str:
    source = resolve_source(source)
    oq, cq = _SOURCE_QUOTES.get(source, ('"', '"'))

    def q(n):
        return quote_ident(n, oq, cq, reserved=_SOURCE_RESERVED)

    full = q(table.name) if not table.schema else f"{q(table.schema)}.{q(table.name)}"
    lines = []
    for col, canon in zip(table.columns, canons):
        null = " NOT NULL" if (col.is_pk or col.nullable is False) else ""
        lines.append(f"    {q(col.name)} {render_source_type(col, canon, source)}{null}")
    if table.pk_columns:
        cols = ", ".join(q(c.name) for c in table.pk_columns)
        lines.append(f"    CONSTRAINT {q('PK_' + table.name)} PRIMARY KEY ({cols})")
    header = ""
    if not SOURCES[source][3]:
        header = f"-- [참고용] {source} 는 SQL DDL 이 없는 원천이라 실행용이 아닌 구조 확인용\n"
    return f"{header}CREATE TABLE {full} (\n" + ",\n".join(lines) + "\n);\n"


# -----------------------------------------------------------------------------------
# 8. 2단계: Iceberg DDL (Presto / Spark)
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
SPARK_RESERVED = {
    "ALL", "AND", "ANY", "AS", "AUTHORIZATION", "BOTH", "CASE", "CAST", "CHECK", "COLLATE", "COLUMN",
    "CONSTRAINT", "CREATE", "CROSS", "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "CURRENT_USER",
    "DISTINCT", "ELSE", "END", "EXCEPT", "FALSE", "FETCH", "FOR", "FOREIGN", "FROM", "FULL", "GRANT",
    "GROUP", "HAVING", "IN", "INNER", "INTERSECT", "INTO", "IS", "JOIN", "LEADING", "LEFT", "NATURAL",
    "NOT", "NULL", "ON", "ONLY", "OR", "ORDER", "OUTER", "OVERLAPS", "PRIMARY", "REFERENCES", "RIGHT",
    "SELECT", "SESSION_USER", "SOME", "TABLE", "THEN", "TO", "TRAILING", "UNION", "UNIQUE", "UNKNOWN",
    "USER", "USING", "WHEN", "WHERE", "WITH",
}


# Iceberg DDL 맨 앞에 붙는 공통 적재 컬럼: (이름, Presto 타입, Spark 타입)
AUDIT_COLUMNS = [
    ("btch_id", "varchar", "string"),          # 배치 ID
    ("base_dt", "date", "date"),               # 기준일
    ("ld_dtm", "timestamp", "timestamp_ntz"),  # 적재 일시
    ("src_sys_cd", "varchar", "string"),       # 원천 시스템 코드
]
# Iceberg 테이블 파티션 컬럼 (같은 기준일을 지우고 다시 적재하는 단위)
PARTITION_COLUMN = "base_dt"


class Options:
    def __init__(self, catalog=None, schema=None, table_prefix="", lowercase=True, sanitize=False,
                 if_not_exists=True, file_format="PARQUET", table_properties=None,
                 comment_source_type=True, time_as="time", tz_as="timestamp with time zone",
                 audit_columns=True, partition_by_base_dt=True):
        self.catalog = catalog or None
        self.schema = schema or None
        self.table_prefix = table_prefix or ""
        self.lowercase = lowercase
        self.sanitize = sanitize
        self.if_not_exists = if_not_exists
        self.file_format = file_format or "PARQUET"
        self.table_properties = dict(table_properties or {})
        self.comment_source_type = comment_source_type
        self.time_as = time_as or "time"                          # time | varchar
        self.tz_as = tz_as or "timestamp with time zone"          # timestamp with time zone | timestamp
        self.audit_columns = list(AUDIT_COLUMNS) if audit_columns is True else list(audit_columns or [])
        # 공통 적재 컬럼에 base_dt 가 있을 때만 파티션을 건다
        has_col = PARTITION_COLUMN in [a[0] for a in self.audit_columns]
        self.partition_column = PARTITION_COLUMN if partition_by_base_dt and has_col else None


def target_name(name: str, opt: Options) -> str:
    if opt.sanitize:
        name = sanitize_name(name)
    return name.lower() if opt.lowercase else name


def presto_type(canon: Canonical, opt: Options) -> Tuple[str, List[str]]:
    k = canon.kind
    if k == BOOLEAN:
        return "boolean", []
    if k in (TINYINT, SMALLINT, INT):                 # Iceberg 에 tinyint/smallint 없음
        return "integer", []
    if k == BIGINT:
        return "bigint", []
    if k == DECIMAL:
        return f"decimal({canon.precision},{canon.scale})", []
    if k == REAL:
        return "real", []
    if k == DOUBLE:
        return "double", []
    if k in (STRING, UUID):                           # Iceberg 문자열은 길이 제약 없음
        return "varchar", []
    if k == BINARY:
        return "varbinary", []
    if k == DATE:
        return "date", []
    if k == TIME:
        w = ["Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar)"] if opt.time_as == "time" else []
        return opt.time_as, w
    if k == TIMESTAMP:
        return "timestamp", []
    if k == TIMESTAMP_TZ:
        if opt.tz_as == "timestamp":
            return "timestamp", ["타임존 정보 제거 → 추출 시 UTC 로 변환해서 적재해야 함"]
        return opt.tz_as, ["Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp)"]
    return "varchar", [f"알 수 없는 중간 타입 {k} → varchar"]


def spark_type(canon: Canonical, opt: Options) -> Tuple[str, List[str]]:
    k = canon.kind
    simple_map = {BOOLEAN: "boolean", TINYINT: "int", SMALLINT: "int", INT: "int", BIGINT: "bigint",
                  REAL: "float", DOUBLE: "double", STRING: "string", UUID: "string", BINARY: "binary",
                  DATE: "date", TIMESTAMP: "timestamp_ntz", TIMESTAMP_TZ: "timestamp"}
    if k == DECIMAL:
        return f"decimal({canon.precision},{canon.scale})", []
    if k == TIME:
        return "string", ["Spark 에는 time 타입이 없어 string 으로 적재"]
    if k in simple_map:
        return simple_map[k], []
    return "string", [f"알 수 없는 중간 타입 {k} → string"]


def _presto_prop(v) -> str:
    s = str(v).strip()
    if s.upper().startswith("ARRAY[") or s.lstrip("-").isdigit() or s.lower() in ("true", "false"):
        return s
    return sql_str(s)


def render_iceberg_table(table: Table, canons: List[Canonical], opt: Options,
                         target: str = "presto", source: str = "") -> Tuple[str, List[Tuple[str, List[str]]]]:
    if target == "spark":
        oq, reserved, type_fn = "`", SPARK_RESERVED, spark_type
    else:
        oq, reserved, type_fn = '"', PRESTO_RESERVED, presto_type

    def q(n):
        return quote_ident(n, oq, reserved=reserved)

    parts = [p for p in (opt.catalog, opt.schema) if p]
    full = ".".join([q(p) for p in parts] + [q(target_name(opt.table_prefix + table.name, opt))])
    col_lines, per_col = [], []
    for name, presto_t, spark_t in opt.audit_columns:          # 공통 적재 컬럼은 항상 맨 앞
        col_lines.append(f"    {q(name)} {spark_t if target == 'spark' else presto_t}")
    for col, canon in zip(table.columns, canons):
        t, w = type_fn(canon, opt)
        line = f"    {q(target_name(col.name, opt))} {t}"
        if opt.comment_source_type:
            src_t = render_source_type(col, canon, source) if source else col.source_type.strip()
            line += f" COMMENT {sql_str('src: ' + src_t)}"
        col_lines.append(line)
        per_col.append((t, w))
    ine = "IF NOT EXISTS " if opt.if_not_exists else ""
    pk_names = [target_name(c.name, opt) for c in table.pk_columns]

    if target == "spark":
        props = OrderedDict([("format-version", "2"), ("write.format.default", opt.file_format.lower())])
        props.update(opt.table_properties)
        tbl = ", ".join(f"{sql_str(k)}={sql_str(v)}" for k, v in props.items())
        part = f"PARTITIONED BY ({q(opt.partition_column)})\n" if opt.partition_column else ""
        sql = (f"CREATE TABLE {ine}{full} (\n" + ",\n".join(col_lines) + "\n)\nUSING iceberg\n" + part +
               f"TBLPROPERTIES ({tbl});\n")
        if pk_names:
            sql += ("-- 원천 PK 를 Iceberg identifier field 로 지정하려면(컬럼이 NOT NULL 이어야 함):\n"
                    f"-- ALTER TABLE {full} SET IDENTIFIER FIELDS {', '.join(q(n) for n in pk_names)};\n")
        return sql, per_col

    props = OrderedDict([("format", opt.file_format)])
    if opt.partition_column:                                   # 추가 테이블 속성의 partitioning 이 있으면 그 값이 우선
        props["partitioning"] = f"ARRAY['{opt.partition_column}']"
    props.update(opt.table_properties)
    with_lines = ",\n".join(f"    {k} = {_presto_prop(v)}" for k, v in props.items())
    sql = f"CREATE TABLE {ine}{full} (\n" + ",\n".join(col_lines) + "\n)\nWITH (\n" + with_lines + "\n);\n"
    if pk_names:
        sql = f"-- 원천 PK: {', '.join(pk_names)} (Iceberg/Presto 는 PK 제약 미지원, 참고용)\n" + sql
    return sql, per_col


# -----------------------------------------------------------------------------------
# 9. 전체 변환
# -----------------------------------------------------------------------------------
REPORT_COLUMNS = ["테이블명", "컬럼명", "원본행", "원천타입", "Max Length", "Precision", "Scale", "PK",
                  "중간타입", "타겟테이블", "타겟컬럼", "타겟타입", "확인사항"]
EXCLUDED = "(제외)"


def _blank(v):
    return "" if v is None else v


# raw 존 규칙: {카탈로그}.{스키마 = 원천 시스템 코드 소문자}.{테이블명 소문자}. 카탈로그와 스키마는 둘 다 직접 입력한다.
def ddl_target(catalog, schema):
    """입력한 카탈로그·스키마 → (소문자 카탈로그, 소문자 스키마). 비었거나 쓸 수 없는 글자가 있으면 ValueError."""
    names, blank, bad = [], [], []
    for label, value in (("카탈로그", catalog), ("원천 시스템 코드(스키마)", schema)):
        name = str(value or "").strip().lower()
        names.append(name)
        if not name:
            blank.append(label)
        elif not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            bad.append(f"{label} '{value}'")
    msg = []
    if blank:
        msg.append(f"{', '.join(blank)} 입력이 비어 있습니다. 입력해야 DDL 을 만듭니다.")
    if bad:
        msg.append(f"{', '.join(bad)} 는 이름으로 쓸 수 없습니다. 영문으로 시작하고 영문·숫자·밑줄(_)만 "
                   "입력하세요 (점·공백·하이픈 불가). 예) ABC 1.0 → abc1")
    if msg:
        raise ValueError(" ".join(msg))
    return names[0], names[1]


class Result:
    def __init__(self):
        self.tables = []
        self.source_ddl = []        # 테이블별 원천 DDL
        self.iceberg_ddl = []       # 테이블별 Iceberg DDL
        self.report = []            # dict 목록 (REPORT_COLUMNS)
        self.issues = []            # 제외된 행/컬럼/테이블

    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.report if r["확인사항"] and r["타겟타입"] != EXCLUDED)

    @property
    def excluded_tables(self) -> List[str]:
        """Data Type 이 있는 컬럼이 없어 통째로 빠진 테이블 (입력 순서, 중복 제거)."""
        out = []
        for i in self.issues:
            if not i.column and "테이블 제외" in i.reason and i.table and i.table not in out:
                out.append(i.table)
        return out

    def header(self) -> str:
        """DDL 맨 위 요약 (SQL 주석이라 그대로 실행해도 됨)."""
        excl = self.excluded_tables
        total = len(self.tables) + len(excl)
        return (f"-- 총 테이블 {total}개 | 생성 {len(self.tables)}개 | 제외 {len(excl)}개\n"
                f"-- 제외 테이블: {', '.join(excl) if excl else '없음'}\n")

    def source_sql(self, with_header: bool = True) -> str:
        body = "\n".join(self.source_ddl)
        return (self.header() + "\n" + body) if with_header else body

    def iceberg_sql(self, with_header: bool = True) -> str:
        body = "\n".join(self.iceberg_ddl)
        return (self.header() + "\n" + body) if with_header else body

    def report_csv(self) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=REPORT_COLUMNS)
        w.writeheader()
        w.writerows(self.report)
        return buf.getvalue()

    def summary(self) -> str:
        ncols = sum(len(t.columns) for t in self.tables)
        msg = f"테이블 {len(self.tables)}개 / 컬럼 {ncols}개 변환, 확인 필요 컬럼 {self.warning_count}개"
        n_tbl = sum(1 for i in self.issues if not i.column and "테이블 제외" in i.reason)
        n_col = len(self.issues) - n_tbl
        if self.issues:
            msg += f", 제외: 테이블 {n_tbl}개 / 행·컬럼 {n_col}개 (리포트 '(제외)' 참고)"
        return msg


def convert_tables(tables: List[Table], source: str, opt: Optional[Options] = None,
                   target: str = "presto", issues: Optional[List[Issue]] = None) -> Result:
    source = resolve_source(source)
    opt = opt or Options()
    res = Result()
    res.tables = tables
    res.issues = list(issues or [])
    for table in tables:
        canons = [to_canonical(c, source) for c in table.columns]
        res.source_ddl.append(render_source_table(table, canons, source))
        sql, per_col = render_iceberg_table(table, canons, opt, target, source)
        res.iceberg_ddl.append(sql)
        tgt_table = target_name(opt.table_prefix + table.name, opt)
        seen = {}
        for col, canon, (ttype, twarns) in zip(table.columns, canons, per_col):
            warns = list(canon.warnings) + list(twarns)
            tcol = target_name(col.name, opt)
            if has_special(col.name) and not opt.sanitize:
                warns.append("컬럼명에 특수문자/한글 포함 → 따옴표로 감쌈 (이름 정리 옵션으로 _ 치환 가능)")
            if tcol in seen:
                warns.append(f"변환 후 컬럼명 중복: '{tcol}' (원천 '{seen[tcol]}' 와 충돌)")
            if tcol in [a[0] for a in opt.audit_columns]:
                warns.append(f"공통 적재 컬럼 '{tcol}' 과 이름이 같음 → DDL 에 중복 컬럼, 원천 컬럼명 변경 필요")
            seen[tcol] = col.name
            res.report.append(OrderedDict([
                ("테이블명", table.name), ("컬럼명", col.name), ("원본행", col.row_no or ""),
                ("원천타입", col.source_type), ("Max Length", _blank(col.length)),
                ("Precision", _blank(col.precision)), ("Scale", _blank(col.scale)),
                ("PK", "Y" if col.is_pk else ""), ("중간타입", canon.describe()),
                ("타겟테이블", tgt_table), ("타겟컬럼", tcol), ("타겟타입", ttype),
                ("확인사항", " | ".join(warns)),
            ]))
    for i in res.issues:
        res.report.append(OrderedDict([
            ("테이블명", i.table), ("컬럼명", i.column), ("원본행", i.row_no), ("원천타입", i.source_type),
            ("Max Length", ""), ("Precision", ""), ("Scale", ""), ("PK", ""), ("중간타입", ""),
            ("타겟테이블", ""), ("타겟컬럼", ""), ("타겟타입", EXCLUDED), ("확인사항", i.reason),
        ]))
    return res


def convert_rows(rows: List[dict], source: str, opt: Optional[Options] = None, target: str = "presto",
                 header_overrides: Optional[Dict[str, str]] = None,
                 only_tables: Optional[List[str]] = None, fill_down_table: bool = False) -> Result:
    tables, issues = rows_to_tables_ex(rows, header_overrides, only_tables, fill_down_table=fill_down_table)
    return convert_tables(tables, source, opt, target, issues)


def parse_properties(text: str) -> Dict[str, str]:
    """'key=value' 를 줄바꿈 또는 ; 로 구분해서 받는다. 예) location=s3a://bkt/lz ; format_version=2"""
    props = OrderedDict()
    for part in re.split(r"[\n;]", text or ""):
        part = part.strip()
        if not part or part.startswith("#"):
            continue
        if "=" not in part:
            raise ValueError(f"테이블 속성 형식 오류(key=value): {part}")
        k, v = part.split("=", 1)
        props[k.strip()] = v.strip()
    return props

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
        data = getattr(item, "data", None)
        if isinstance(item, dict):
            data = item
        if isinstance(data, dict) and data:                    # Data(행 하나) 또는 Data(text=표)
            if _is_row_dict(data):
                rows.append(dict(data))
                continue
            text = data.get("text") or data.get("content")
            if text:
                rows.extend(parse_table_text(str(text)))
                continue
        text = getattr(item, "text", None)
        if text is None and isinstance(item, str):
            text = item
        if text:                                               # Message / 문자열 (CSV, TSV, 마크다운 표)
            rows.extend(parse_table_text(str(text)))
    return rows


# 원천 시스템 (tools/build_langflow_component.py 가 시스템별 파일을 만들 때 채운다)
SOURCE_KEY = "oracle"          # 타입 매핑 규칙: mssql / oracle / db2 / mysql / veeva / sap_abap / maximo / salesforce
SOURCE_LABEL = "Oracle 11.2.0.4"      # 화면 표시용. 예) Oracle 11.2.0.4


class SourceToIcebergDDLOracle11204(Component):
    display_name = "Iceberg DDL · Oracle 11.2.0.4"
    description = ("Oracle 11.2.0.4 테이블/컬럼 메타데이터(Schema·Table·Column·Data Type·Max Length·"
                   "Precision·Scale·PK)를 받아 원천 DDL 과 Apache Iceberg(Presto) DDL 을 텍스트로 만든다.")
    icon = "database"
    name = "SourceToIcebergDDLOracle11204"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="원천 메타데이터",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="엑셀 파싱 결과. 1행 헤더: Schema, Table, Column, Data Type, Max Length, Precision, Scale, PK(Y/N), Nullable(Y/N)",
        ),
        MessageTextInput(name="catalog", display_name="카탈로그", value="", required=True,
                         info="필수. 테이블을 만들 Iceberg 카탈로그 이름. 비우면 오류. "
                              "영문·숫자·밑줄만 가능 (점·공백 불가)"),
        MessageTextInput(name="schema_name", display_name="원천 시스템 코드 (스키마)", value="", required=True,
                         info="필수. 소문자로 바뀌어 스키마가 됨. 예) abc → {카탈로그}.abc.table_temp. 비우면 오류. "
                              "영문·숫자·밑줄만 가능 (점·공백 불가)"),
        MessageTextInput(name="table_prefix", display_name="테이블명 접두어", value="", advanced=True,
                         info="예) lz_ora_"),
        DropdownInput(name="target_engine", display_name="타겟 엔진", options=["presto", "spark"],
                      value="presto", advanced=True),
        DropdownInput(name="time_as", display_name="TIME 처리", options=["time", "varchar"],
                      value="time", advanced=True, info="Presto Iceberg 가 time 미지원이면 varchar"),
        DropdownInput(name="tz_as", display_name="타임존 timestamp 처리",
                      options=["timestamp with time zone", "timestamp"],
                      value="timestamp with time zone", advanced=True,
                      info="미지원이면 timestamp (추출 시 UTC 변환 필요)"),
        BoolInput(name="lowercase", display_name="이름 소문자 변환", value=True, advanced=True),
        BoolInput(name="sanitize", display_name="이름 정리(특수문자 → _)", value=False, advanced=True),
        BoolInput(name="if_not_exists", display_name="IF NOT EXISTS", value=True, advanced=True),
        BoolInput(name="comment_source_type", display_name="컬럼 COMMENT 에 원천 타입", value=True,
                  advanced=True),
        MessageTextInput(name="file_format", display_name="파일 포맷", value="PARQUET", advanced=True),
        MultilineInput(name="table_properties", display_name="추가 테이블 속성", value="", advanced=True,
                       info="한 줄에 key=value. 예) location=s3a://bucket/landing"),
        MultilineInput(name="header_mapping", display_name="헤더 매핑(JSON)", value="", advanced=True,
                       info='헤더 이름이 다를 때. 예) {"table": "TBL_NM", "column": "COL_NM", "type": "DATA_TYPE"}'),
        MessageTextInput(name="only_tables", display_name="대상 테이블(콤마 구분)", value="", advanced=True,
                         info="비우면 전체"),
        BoolInput(name="audit_columns", display_name="공통 적재 컬럼 추가", value=True, advanced=True,
                  info="Iceberg DDL 맨 앞에 btch_id varchar, base_dt date, ld_dtm timestamp, src_sys_cd varchar"),
        BoolInput(name="partition_by_base_dt", display_name="base_dt 파티션", value=True, advanced=True,
                  info="Iceberg DDL 에 partitioning = ARRAY['base_dt'] 추가. "
                       "공통 적재 컬럼을 끄면 적용 안 됨. 추가 테이블 속성에 partitioning 을 쓰면 그 값이 우선"),
        BoolInput(name="fill_down_table", display_name="빈 Table 은 윗 행 이어쓰기", value=False, advanced=True,
                  info="엑셀에서 Table 셀을 병합한 경우에만 켜기. 끄면 Table 이 빈 행은 제외"),
    ]

    outputs = [
        Output(display_name="원천 DDL", name="source_ddl", method="build_source_ddl"),
        Output(display_name="Iceberg DDL", name="iceberg_ddl", method="build_iceberg_ddl"),
        Output(display_name="매핑 리포트", name="mapping_report", method="build_mapping_report"),
    ]

    def _convert(self):
        # 카탈로그·스키마가 비었으면 여기서 멈춘다 (세 출력 모두 이 함수를 거치므로 뒤 노드로 흐르지 않음)
        catalog, schema = ddl_target(getattr(self, "catalog", ""), getattr(self, "schema_name", ""))
        rows = collect_rows(self.metadata)
        if not rows:
            raise ValueError("메타데이터 행이 없습니다. 입력(엑셀 파싱 결과)을 확인하세요.")
        header_overrides = None
        if (self.header_mapping or "").strip():
            header_overrides = json.loads(self.header_mapping)
        only = [t.strip() for t in (self.only_tables or "").split(",") if t.strip()] or None
        opt = Options(
            catalog=catalog,
            schema=schema,
            table_prefix=(self.table_prefix or "").strip(),
            lowercase=bool(self.lowercase),
            sanitize=bool(self.sanitize),
            if_not_exists=bool(self.if_not_exists),
            file_format=(self.file_format or "PARQUET").strip(),
            table_properties=parse_properties(self.table_properties or ""),
            comment_source_type=bool(self.comment_source_type),
            time_as=self.time_as,
            tz_as=self.tz_as,
            audit_columns=bool(getattr(self, "audit_columns", True)),
            partition_by_base_dt=bool(getattr(self, "partition_by_base_dt", True)),
        )
        result = convert_rows(rows, resolve_source(SOURCE_KEY), opt, self.target_engine or "presto",
                              header_overrides=header_overrides, only_tables=only,
                              fill_down_table=bool(getattr(self, "fill_down_table", False)))
        self.status = result.summary()
        return result

    def build_source_ddl(self) -> Message:
        return Message(text=self._convert().source_sql())

    def build_iceberg_ddl(self) -> Message:
        return Message(text=self._convert().iceberg_sql())

    def build_mapping_report(self) -> DataFrame:
        return DataFrame(self._convert().report)
