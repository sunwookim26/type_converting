"""2단계: Presto(watsonx.data) Iceberg 커넥터용 CREATE TABLE.

참고:
- Iceberg 에는 tinyint/smallint 가 없어 integer 로 올린다.
- Iceberg 문자열은 길이 제약이 없다 → varchar (char/varchar(n) 사용 안 함).
- PK 제약은 지원하지 않으므로 주석으로만 남긴다.
- time / timestamp with time zone 은 Presto 버전에 따라 Iceberg 지원 여부가 달라
  리포트에 확인 경고를 남긴다(옵션으로 대체 타입 지정 가능).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .. import model as m
from ..model import Canonical, Column, Table
from ._common import quote_ident, sql_str

NAME = "presto"

# Presto 예약어(따옴표 필요)
RESERVED = {
    "ALTER", "AND", "AS", "BETWEEN", "BY", "CASE", "CAST", "CONSTRAINT", "CREATE", "CROSS", "CUBE",
    "CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "CURRENT_USER", "DEALLOCATE", "DELETE",
    "DESCRIBE", "DISTINCT", "DROP", "ELSE", "END", "ESCAPE", "EXCEPT", "EXECUTE", "EXISTS", "EXTRACT",
    "FALSE", "FOR", "FROM", "FULL", "GROUP", "GROUPING", "HAVING", "IN", "INNER", "INSERT", "INTERSECT",
    "INTO", "IS", "JOIN", "LEFT", "LIKE", "LOCALTIME", "LOCALTIMESTAMP", "NATURAL", "NORMALIZE", "NOT",
    "NULL", "ON", "OR", "ORDER", "OUTER", "PREPARE", "RECURSIVE", "RIGHT", "ROLLUP", "SELECT", "TABLE",
    "THEN", "TRUE", "UESCAPE", "UNION", "UNNEST", "USING", "VALUES", "WHEN", "WHERE", "WITH",
}


@dataclass
class Options:
    catalog: Optional[str] = None
    schema: Optional[str] = None
    table_prefix: str = ""
    lowercase: bool = True
    sanitize: bool = False
    if_not_exists: bool = True
    file_format: str = "PARQUET"
    table_properties: Dict[str, str] = field(default_factory=dict)
    comment_source_type: bool = False
    time_as: str = "time"                        # time | varchar
    tz_as: str = "timestamp with time zone"      # timestamp with time zone | timestamp


def render_type(canon: Canonical, opt: Options) -> Tuple[str, List[str]]:
    k = canon.kind
    warns: List[str] = []
    if k == m.BOOLEAN:
        return "boolean", warns
    if k in (m.TINYINT, m.SMALLINT, m.INT):
        return "integer", warns
    if k == m.BIGINT:
        return "bigint", warns
    if k == m.DECIMAL:
        return f"decimal({canon.precision},{canon.scale})", warns
    if k == m.REAL:
        return "real", warns
    if k == m.DOUBLE:
        return "double", warns
    if k in (m.STRING, m.UUID):
        return "varchar", warns
    if k == m.BINARY:
        return "varbinary", warns
    if k == m.DATE:
        return "date", warns
    if k == m.TIME:
        if opt.time_as == "time":
            warns.append("Presto Iceberg time 타입 지원 여부 확인 필요(미지원이면 --time-as varchar)")
        return opt.time_as, warns
    if k == m.TIMESTAMP:
        return "timestamp", warns
    if k == m.TIMESTAMP_TZ:
        if opt.tz_as == "timestamp":
            warns.append("타임존 정보 제거 → 추출 시 UTC 로 변환해서 적재해야 함")
        else:
            warns.append("Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 --tz-as timestamp)")
        return opt.tz_as, warns
    warns.append(f"알 수 없는 중간 타입 {k} → varchar")
    return "varchar", warns


def _name(n: str, opt: Options) -> str:
    from ._common import sanitize
    if opt.sanitize:
        n = sanitize(n)
    return n.lower() if opt.lowercase else n


def table_name(table: Table, opt: Options) -> str:
    return _name(opt.table_prefix + table.name, opt)


def column_name(col: Column, opt: Options) -> str:
    return _name(col.name, opt)


def render_table(table: Table, canon_list: List[Canonical], opt: Options) -> Tuple[str, List[Tuple[str, List[str]]]]:
    def q(n: str) -> str:
        return quote_ident(n, '"', reserved=RESERVED)

    parts = [p for p in (opt.catalog, opt.schema) if p]
    full = ".".join([q(p) for p in parts] + [q(table_name(table, opt))])

    col_lines: List[str] = []
    per_col: List[Tuple[str, List[str]]] = []
    for col, canon in zip(table.columns, canon_list):
        t, w = render_type(canon, opt)
        line = f"    {q(column_name(col, opt))} {t}"
        if opt.comment_source_type:
            line += f" COMMENT {sql_str('src: ' + col.source_type)}"
        col_lines.append(line)
        per_col.append((t, w))

    props = {"format": opt.file_format}
    props.update(opt.table_properties)
    with_lines = ",\n".join(f"    {k} = {_prop_value(v)}" for k, v in props.items())

    ine = "IF NOT EXISTS " if opt.if_not_exists else ""
    sql = f"CREATE TABLE {ine}{full} (\n" + ",\n".join(col_lines) + "\n)\nWITH (\n" + with_lines + "\n);\n"
    pks = table.pk_columns
    if pks:
        names = ", ".join(column_name(c, opt) for c in pks)
        sql = f"-- 원천 PK: {names} (Iceberg/Presto 는 PK 제약 미지원, 참고용)\n" + sql
    return sql, per_col


def _prop_value(v: str) -> str:
    s = str(v).strip()
    if s.upper().startswith("ARRAY[") or s.lstrip("-").isdigit() or s.lower() in ("true", "false"):
        return s
    return sql_str(s)
