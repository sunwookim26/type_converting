"""MySQL / MariaDB 타입 → 중간 타입."""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, binary, decimal, float_by_bits, simple, string

NAME = "mysql"
DESCRIPTION = "MySQL 5.7/8.x, MariaDB"


def _bit(ctx: Ctx) -> Canonical:
    if ctx.p in (None, 1):
        return Canonical(m.BOOLEAN)
    return Canonical(m.BIGINT, warnings=[f"BIT({ctx.p}) → BIGINT(비트값 정수) 로 변환"])


def _tinyint(ctx: Ctx) -> Canonical:
    c = Canonical(m.SMALLINT)
    if ctx.p == 1:
        c.warnings.append("TINYINT(1) 은 보통 boolean 용도 → 필요 시 BOOLEAN 으로 변경 검토")
    return c


RULES = {
    "BIT": _bit,
    "BOOL": simple(m.BOOLEAN),
    "TINYINT": _tinyint,
    "TINYINT UNSIGNED": simple(m.SMALLINT),
    "SMALLINT": simple(m.SMALLINT),
    "SMALLINT UNSIGNED": simple(m.INT),
    "MEDIUMINT": simple(m.INT),
    "MEDIUMINT UNSIGNED": simple(m.INT),
    "INT": simple(m.INT),
    "INT UNSIGNED": simple(m.BIGINT),
    "BIGINT": simple(m.BIGINT),
    "BIGINT UNSIGNED": decimal(fixed_p=20, fixed_s=0),
    "DECIMAL": decimal(default_p=10, default_s=0),
    "DECIMAL UNSIGNED": decimal(default_p=10, default_s=0),
    "FLOAT": float_by_bits(),
    "DOUBLE": simple(m.DOUBLE),
    "DATE": simple(m.DATE),
    "TIME": simple(m.TIME, note="MySQL TIME 은 -838:59:59~838:59:59 범위 → 24시간 초과 값 확인 필요"),
    "DATETIME": simple(m.TIMESTAMP),
    "TIMESTAMP": simple(m.TIMESTAMP, note="MySQL TIMESTAMP 는 UTC 저장/세션 타임존 변환 → 추출 타임존 고정 필요"),
    "YEAR": simple(m.SMALLINT),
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

ALIASES = {
    "BOOLEAN": "BOOL",
    "INTEGER": "INT",
    "INTEGER UNSIGNED": "INT UNSIGNED",
    "DEC": "DECIMAL",
    "NUMERIC": "DECIMAL",
    "FIXED": "DECIMAL",
    "REAL": "DOUBLE",
    "DOUBLE PRECISION": "DOUBLE",
    "POINT": "GEOMETRY",
    "LINESTRING": "GEOMETRY",
    "POLYGON": "GEOMETRY",
}
