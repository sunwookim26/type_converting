"""(옵션) Spark SQL Iceberg CREATE TABLE.

Presto 와 같은 테이블을 Spark 로 만들어야 할 때 비교/대체용.
Spark 3.4+ 기준: timestamp_ntz = Iceberg timestamp, timestamp = Iceberg timestamptz.
"""
from __future__ import annotations

from typing import List, Tuple

from .. import model as m
from ..model import Canonical, Table
from ._common import quote_ident, sql_str
from .presto_iceberg import Options, column_name, table_name

NAME = "spark"

RESERVED = {
    "ALL", "AND", "ANY", "AS", "AUTHORIZATION", "BOTH", "CASE", "CAST", "CHECK", "COLLATE", "COLUMN",
    "CONSTRAINT", "CREATE", "CROSS", "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "CURRENT_USER",
    "DISTINCT", "ELSE", "END", "EXCEPT", "FALSE", "FETCH", "FOR", "FOREIGN", "FROM", "FULL", "GRANT",
    "GROUP", "HAVING", "IN", "INNER", "INTERSECT", "INTO", "IS", "JOIN", "LEADING", "LEFT", "NATURAL",
    "NOT", "NULL", "ON", "ONLY", "OR", "ORDER", "OUTER", "OVERLAPS", "PRIMARY", "REFERENCES", "RIGHT",
    "SELECT", "SESSION_USER", "SOME", "TABLE", "THEN", "TO", "TRAILING", "UNION", "UNIQUE", "UNKNOWN",
    "USER", "USING", "WHEN", "WHERE", "WITH",
}


def render_type(canon: Canonical, opt: Options) -> Tuple[str, List[str]]:
    k = canon.kind
    if k == m.BOOLEAN:
        return "boolean", []
    if k in (m.TINYINT, m.SMALLINT, m.INT):
        return "int", []
    if k == m.BIGINT:
        return "bigint", []
    if k == m.DECIMAL:
        return f"decimal({canon.precision},{canon.scale})", []
    if k == m.REAL:
        return "float", []
    if k == m.DOUBLE:
        return "double", []
    if k in (m.STRING, m.UUID):
        return "string", []
    if k == m.BINARY:
        return "binary", []
    if k == m.DATE:
        return "date", []
    if k == m.TIME:
        return "string", ["Spark 에는 time 타입이 없어 string 으로 적재"]
    if k == m.TIMESTAMP:
        return "timestamp_ntz", []
    if k == m.TIMESTAMP_TZ:
        return "timestamp", []
    return "string", [f"알 수 없는 중간 타입 {k} → string"]


def render_table(table: Table, canon_list: List[Canonical], opt: Options):
    def q(n: str) -> str:
        return quote_ident(n, "`", reserved=RESERVED)

    parts = [p for p in (opt.catalog, opt.schema) if p]
    full = ".".join([q(p) for p in parts] + [q(table_name(table, opt))])
    col_lines, per_col = [], []
    for col, canon in zip(table.columns, canon_list):
        t, w = render_type(canon, opt)
        line = f"    {q(column_name(col, opt))} {t}"
        if opt.comment_source_type:
            line += f" COMMENT {sql_str('src: ' + col.source_type)}"
        col_lines.append(line)
        per_col.append((t, w))
    props = {"format-version": "2", "write.format.default": opt.file_format.lower()}
    props.update(opt.table_properties)
    tbl = ", ".join(f"{sql_str(k)}={sql_str(v)}" for k, v in props.items())
    ine = "IF NOT EXISTS " if opt.if_not_exists else ""
    sql = (f"CREATE TABLE {ine}{full} (\n" + ",\n".join(col_lines) + "\n)\nUSING iceberg\n"
           f"TBLPROPERTIES ({tbl});\n")
    pks = table.pk_columns
    if pks:
        names = ", ".join(q(column_name(c, opt)) for c in pks)
        sql += (f"-- 원천 PK 를 Iceberg identifier field 로 지정하려면(컬럼이 NOT NULL 이어야 함):\n"
                f"-- ALTER TABLE {full} SET IDENTIFIER FIELDS {names};\n")
    return sql, per_col
