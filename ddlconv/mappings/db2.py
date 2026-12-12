"""IBM Db2 LUW (11.1 등) 타입 → 중간 타입."""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, frac_digits, binary, decimal, simple, string

NAME = "db2"
DESCRIPTION = "IBM Db2 LUW 11.x"


def _timestamp(ctx: Ctx) -> Canonical:
    c = Canonical(m.TIMESTAMP)
    # Db2 TIMESTAMP 기본 정밀도는 6, 최대 12
    fd = frac_digits(ctx)
    if fd is not None and fd > 6:
        c.warnings.append(f"TIMESTAMP({fd}) → 마이크로초(6자리)까지 보존")
    return c


def _decfloat(ctx: Ctx) -> Canonical:
    c = Canonical(m.DOUBLE)
    c.warnings.append("DECFLOAT → DOUBLE 로 변환(정밀도 손실 가능). 금액이면 DECIMAL(31,x) 등 명시 검토")
    return c


RULES = {
    "BOOLEAN": simple(m.BOOLEAN),
    "SMALLINT": simple(m.SMALLINT),
    "INTEGER": simple(m.INT),
    "BIGINT": simple(m.BIGINT),
    "DECIMAL": decimal(default_p=5, default_s=0),   # Db2 기본 DECIMAL = (5,0)
    "DECFLOAT": _decfloat,
    "REAL": simple(m.REAL),
    "DOUBLE": simple(m.DOUBLE),
    "FLOAT": simple(m.DOUBLE),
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
    "DATE": simple(m.DATE),
    "TIME": simple(m.TIME),
    "TIMESTAMP": _timestamp,
    "XML": string(note="XML → 문자열(XMLSERIALIZE)로 적재"),
}

ALIASES = {
    "INT": "INTEGER",
    "DEC": "DECIMAL",
    "NUMERIC": "DECIMAL",
    "NUM": "DECIMAL",
    "DOUBLE PRECISION": "DOUBLE",
    "CHARACTER": "CHAR",
    "CHARACTER VARYING": "VARCHAR",
    "CHAR VARYING": "VARCHAR",
    "CHARACTER LARGE OBJECT": "CLOB",
    "BINARY LARGE OBJECT": "BLOB",
    "CHARACTER FOR BIT DATA": "CHAR FOR BIT DATA",
    "BOOL": "BOOLEAN",
}
