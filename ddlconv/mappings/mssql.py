"""MS SQL Server (2012/2017/2019) 타입 → 중간 타입."""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, frac_digits, binary, decimal, float_by_bits, simple, string

NAME = "mssql"
DESCRIPTION = "MS SQL Server 2012~2019"


def _datetime2(ctx: Ctx) -> Canonical:
    c = Canonical(m.TIMESTAMP)
    fd = frac_digits(ctx)
    if fd is not None and fd > 6:
        c.warnings.append(f"소수초 {fd}자리 → Iceberg 는 마이크로초(6자리)까지, 100ns 단위 절삭")
    return c


def _datetimeoffset(ctx: Ctx) -> Canonical:
    c = _datetime2(ctx)
    c.kind = m.TIMESTAMP_TZ
    return c


def _time(ctx: Ctx) -> Canonical:
    c = Canonical(m.TIME)
    fd = frac_digits(ctx)
    if fd is not None and fd > 6:
        c.warnings.append(f"time({fd}) → 마이크로초까지만 보존")
    return c


RULES = {
    "BIT": simple(m.BOOLEAN),
    # SQL Server tinyint 는 0~255(부호 없음) 이므로 SMALLINT 로 올린다
    "TINYINT": simple(m.SMALLINT),
    "SMALLINT": simple(m.SMALLINT),
    "INT": simple(m.INT),
    "BIGINT": simple(m.BIGINT),
    "DECIMAL": decimal(default_p=18, default_s=0),
    "NUMERIC": decimal(default_p=18, default_s=0),
    "MONEY": decimal(fixed_p=19, fixed_s=4),
    "SMALLMONEY": decimal(fixed_p=10, fixed_s=4),
    "FLOAT": float_by_bits(),
    "REAL": simple(m.REAL),
    "DATE": simple(m.DATE),
    "TIME": _time,
    "DATETIME": simple(m.TIMESTAMP),
    "DATETIME2": _datetime2,
    "SMALLDATETIME": simple(m.TIMESTAMP),
    "DATETIMEOFFSET": _datetimeoffset,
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
    # timestamp/rowversion 은 날짜가 아니라 8바이트 버전 값
    "ROWVERSION": binary(note="rowversion(=timestamp) 은 날짜가 아닌 8바이트 버전 값 → BINARY"),
    "TIMESTAMP": binary(note="SQL Server timestamp 는 rowversion(8바이트 버전 값) → BINARY"),
    "SQL_VARIANT": string(note="sql_variant → 문자열로 적재, 원천 값 형태 확인 필요"),
    "HIERARCHYID": binary(note="hierarchyid → BINARY, 필요 시 ToString() 으로 추출 검토"),
    "GEOGRAPHY": binary(note="geography → BINARY(WKB), 필요 시 WKT 문자열 추출 검토"),
    "GEOMETRY": binary(note="geometry → BINARY(WKB), 필요 시 WKT 문자열 추출 검토"),
}

ALIASES = {
    "INTEGER": "INT",
    "DEC": "DECIMAL",
    "DOUBLE PRECISION": "FLOAT",
    "CHARACTER": "CHAR",
    "CHARACTER VARYING": "VARCHAR",
    "NATIONAL CHAR": "NCHAR",
    "NATIONAL CHARACTER": "NCHAR",
    "NATIONAL CHARACTER VARYING": "NVARCHAR",
    "NATIONAL CHAR VARYING": "NVARCHAR",
    "BINARY VARYING": "VARBINARY",
}
