"""엑셀 → (원천 DDL, Iceberg DDL, 변환 리포트) 를 만드는 핵심 로직."""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from typing import List

from .mappings import resolve_source, to_canonical
from .model import Canonical, Table
from .targets import TARGETS, source_ddl
from .targets._common import has_special
from .targets.presto_iceberg import Options


@dataclass
class ReportRow:
    table: str
    column: str
    row_no: object
    source_type: str
    precision: object
    scale: object
    pk: str
    canonical: str
    target_table: str
    target_column: str
    target_type: str
    warnings: str


@dataclass
class Result:
    source_ddl: List[str] = field(default_factory=list)
    target_ddl: List[str] = field(default_factory=list)
    report: List[ReportRow] = field(default_factory=list)
    tables: List[Table] = field(default_factory=list)

    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.report if r.warnings)


def _canon_str(c: Canonical) -> str:
    if c.precision is not None:
        return f"{c.kind}({c.precision},{c.scale})"
    if c.length is not None:
        return f"{c.kind}({c.length})"
    return c.kind


def convert_tables(tables: List[Table], source: str, target: str, opt: Options) -> Result:
    source = resolve_source(source)
    tmod = TARGETS[target]
    res = Result(tables=tables)
    for table in tables:
        canons = [to_canonical(c, source) for c in table.columns]
        res.source_ddl.append(source_ddl.render_table(table, canons, source))
        sql, per_col = tmod.render_table(table, canons, opt)
        res.target_ddl.append(sql)
        tgt_table = tmod.table_name(table, opt)

        seen = {}
        for col, canon, (ttype, twarns) in zip(table.columns, canons, per_col):
            warns = list(canon.warnings) + list(twarns)
            tcol = tmod.column_name(col, opt)
            if has_special(col.name) and not opt.sanitize:
                warns.append("컬럼명에 특수문자/한글 포함 → 따옴표로 감쌈, 필요 시 --sanitize")
            if tcol in seen:
                warns.append(f"변환 후 컬럼명 중복: '{tcol}' (원천 '{seen[tcol]}' 와 충돌)")
            seen[tcol] = col.name
            res.report.append(ReportRow(
                table=table.name, column=col.name, row_no=col.row_no or "",
                source_type=col.source_type,
                precision="" if col.precision is None else col.precision,
                scale="" if col.scale is None else col.scale,
                pk="Y" if col.is_pk else "",
                canonical=_canon_str(canon), target_table=tgt_table, target_column=tcol,
                target_type=ttype, warnings=" | ".join(warns),
            ))
    return res


def write_outputs(res: Result, out_dir: str, split: bool = False, prefix: str = "") -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def _w(name: str, text: str):
        p = os.path.join(out_dir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        written.append(p)

    if split:
        for t, s_sql, t_sql in zip(res.tables, res.source_ddl, res.target_ddl):
            _w(f"{prefix}{t.name}.source.sql".replace("/", "_"), s_sql)
            _w(f"{prefix}{t.name}.iceberg.sql".replace("/", "_"), t_sql)
    else:
        _w(f"{prefix}source_ddl.sql", "\n".join(res.source_ddl))
        _w(f"{prefix}iceberg_ddl.sql", "\n".join(res.target_ddl))

    rp = os.path.join(out_dir, f"{prefix}type_mapping_report.csv")
    with open(rp, "w", newline="", encoding="utf-8-sig") as f:  # 엑셀에서 한글 안 깨지게 BOM
        w = csv.writer(f)
        w.writerow(["테이블명", "컬럼명", "엑셀행", "원천타입", "precision", "scale", "PK",
                    "중간타입", "타겟테이블", "타겟컬럼", "타겟타입", "확인사항"])
        for r in res.report:
            w.writerow([r.table, r.column, r.row_no, r.source_type, r.precision, r.scale, r.pk,
                        r.canonical, r.target_table, r.target_column, r.target_type, r.warnings])
    written.append(rp)
    return written
