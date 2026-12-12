"""1단계: 원천 기준 DDL.

엑셀의 타입/precision/scale 을 원천 DBMS 문법 그대로 다시 조립한다.
엑셀 내용을 눈으로 검증하거나, 실제 원천의 DDL 과 diff 해 볼 때 쓰는 용도.
SAP/Veeva/ADF 처럼 SQL DDL 이 없는 원천은 '참고용' 으로 같은 형태로 만든다.
"""
from __future__ import annotations

from typing import List

from .. import model as m
from ..model import Canonical, Column, Table
from ..typeparse import parse_type
from ._common import quote_ident

# 길이/정밀도를 붙이면 안 되는 타입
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

_QUOTES = {
    "mssql": ("[", "]"),
    "mysql": ("`", "`"),
}

_EXECUTABLE = {"mssql", "oracle", "db2", "mysql"}

# 원천 DBMS 들에서 공통으로 문제 되는 예약어 (컬럼명으로 흔히 나오는 것 위주)
_RESERVED = {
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
        return col.source_type.strip()  # 엑셀에 이미 괄호까지 적혀 있으면 그대로
    base = pt.base
    if base in _TEMPORAL:
        if source == "mssql" and base == "TIMESTAMP":   # SQL Server timestamp = rowversion
            return base
        p, s = col.precision, col.scale
        fd = s if (p is not None and p > 9) else p
        if fd is None or base.startswith("TIMESTAMP WITH"):
            return base
        return f"{base}({fd})"
    if base in _NO_PARAMS:
        return base
    if canon.kind in (m.STRING, m.BINARY):
        if col.is_max or (col.precision is not None and col.precision < 0):
            return f"{base}(MAX)" if source == "mssql" else base
        if col.precision is not None:
            return f"{base}({col.precision})"
        return base
    if canon.kind == m.DECIMAL and col.precision is not None:
        if col.scale is not None:
            return f"{base}({col.precision},{col.scale})"
        return f"{base}({col.precision})"
    return base


def render_table(table: Table, canon_list: List[Canonical], source: str) -> str:
    oq, cq = _QUOTES.get(source, ('"', '"'))

    def q(n: str) -> str:
        return quote_ident(n, oq, cq, reserved=_RESERVED)

    full = q(table.name) if not table.schema else f"{q(table.schema)}.{q(table.name)}"
    lines = []
    for col, canon in zip(table.columns, canon_list):
        t = render_source_type(col, canon, source)
        null = " NOT NULL" if (col.is_pk or col.nullable is False) else ""
        lines.append(f"    {q(col.name)} {t}{null}")
    pks = table.pk_columns
    if pks:
        cname = q(f"PK_{table.name}")
        lines.append(f"    CONSTRAINT {cname} PRIMARY KEY ({', '.join(q(c.name) for c in pks)})")
    header = ""
    if source not in _EXECUTABLE:
        header = f"-- [참고용] {source} 는 SQL DDL 이 없는 원천이라 실행용이 아닌 구조 확인용입니다\n"
    return f"{header}CREATE TABLE {full} (\n" + ",\n".join(lines) + "\n);\n"
