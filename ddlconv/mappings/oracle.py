"""Oracle (10g/11g 이상) 타입 → 중간 타입."""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, frac_digits, binary, decimal, simple, string

NAME = "oracle"
DESCRIPTION = "Oracle 10g/11g/12c+"

# NUMBER (precision 없음) 은 임의 정밀도 → DECIMAL(38,10) 가정 + 경고
_number_rule = decimal()


def _float(ctx: Ctx) -> Canonical:
    # Oracle FLOAT(n) 의 n 은 이진 자릿수(1~126). 의미상 NUMBER 계열이지만 DOUBLE 로 둔다
    c = Canonical(m.DOUBLE)
    c.warnings.append("Oracle FLOAT 는 10진 NUMBER 계열 → DOUBLE 로 변환, 정밀도 확인 필요")
    return c


def _timestamp(ctx: Ctx) -> Canonical:
    c = Canonical(m.TIMESTAMP)
    fd = frac_digits(ctx)
    if fd is not None and fd > 6:
        c.warnings.append(f"소수초 {fd}자리 → 마이크로초(6자리)까지 보존")
    return c


def _timestamp_tz(ctx: Ctx) -> Canonical:
    c = _timestamp(ctx)
    c.kind = m.TIMESTAMP_TZ
    return c


def _timestamp_ltz(ctx: Ctx) -> Canonical:
    c = _timestamp_tz(ctx)
    c.warnings.append("WITH LOCAL TIME ZONE → 세션 타임존 기준으로 추출되므로 추출 시 타임존 고정 필요")
    return c


RULES = {
    "NUMBER": _number_rule,
    "FLOAT": _float,
    "BINARY_FLOAT": simple(m.REAL),
    "BINARY_DOUBLE": simple(m.DOUBLE),
    # Oracle DATE 는 시분초까지 포함
    "DATE": simple(m.TIMESTAMP, note="Oracle DATE 는 시분초 포함 → TIMESTAMP"),
    "TIMESTAMP": _timestamp,
    "TIMESTAMP WITH TIME ZONE": _timestamp_tz,
    "TIMESTAMP WITH LOCAL TIME ZONE": _timestamp_ltz,
    "INTERVAL YEAR TO MONTH": string(note="INTERVAL → 문자열로 적재"),
    "INTERVAL DAY TO SECOND": string(note="INTERVAL → 문자열로 적재"),
    "CHAR": string(fixed=True),
    "NCHAR": string(fixed=True),
    "VARCHAR2": string(),
    "NVARCHAR2": string(),
    "VARCHAR": string(),
    "LONG": string(note="LONG 은 추출 제약이 많음(1개 테이블 1컬럼, 일부 함수 불가) 확인 필요"),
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

# Oracle 의 INTEGER/INT/SMALLINT 는 실제로 NUMBER(38,0)
RULES["INTEGER"] = decimal(fixed_p=38, fixed_s=0)

ALIASES = {
    "INT": "INTEGER",
    "SMALLINT": "INTEGER",
    "DECIMAL": "NUMBER",
    "NUMERIC": "NUMBER",
    "DEC": "NUMBER",
    "REAL": "FLOAT",
    "DOUBLE PRECISION": "FLOAT",
    "CHARACTER": "CHAR",
}
