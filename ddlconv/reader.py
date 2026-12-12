"""메타데이터 엑셀/CSV 읽기.

기본 가정: 1행이 헤더, 한 행 = 한 컬럼.
헤더 이름은 아래 HEADER_ALIASES 중 하나면 자동 인식하고,
다르면 설정 파일(config.json)의 "columns" 로 지정한다.
테이블명 셀이 비어 있으면(병합 셀 등) 윗 행의 테이블명을 이어서 쓴다.
"""
from __future__ import annotations

import csv
import os
import re
from collections import OrderedDict
from typing import Dict, Iterable, List, Optional

from .model import Column, Table
from .typeparse import to_int

# 논리 필드 -> 헤더 후보 (공백/대소문자/밑줄 무시하고 비교)
HEADER_ALIASES: Dict[str, List[str]] = {
    "schema": ["스키마", "스키마명", "schema", "schema_name", "owner", "table_schema"],
    "table": ["테이블명", "테이블", "테이블물리명", "table", "table_name", "tablename", "tbl_name"],
    "column": ["컬럼명", "컬럼", "칼럼명", "컬럼물리명", "column", "column_name", "columnname", "col_name"],
    "type": ["데이터타입", "데이터 타입", "타입", "type", "data_type", "datatype", "column_type"],
    "precision": ["precision", "정밀도", "길이", "자릿수", "length", "data_length", "data_precision",
                  "numeric_precision", "character_maximum_length", "size"],
    "scale": ["scale", "소수점", "소수자릿수", "data_scale", "numeric_scale"],
    "pk": ["pk여부", "pk", "pk_yn", "primary_key", "is_pk", "기본키", "키"],
    "nullable": ["null여부", "nullable", "null_yn", "is_nullable", "null허용"],
    "comment": ["컬럼설명", "설명", "comment", "description", "컬럼한글명", "논리명"],
}

REQUIRED = ("table", "column", "type")

_TRUE = {"Y", "YES", "TRUE", "1", "O", "PK", "V", "√", "✓", "✔", "●", "T"}
_FALSE = {"N", "NO", "FALSE", "0", "X", "F"}


def _norm(s) -> str:
    return re.sub(r"[\s_\-]", "", str(s or "")).lower()


def _truthy(v) -> Optional[bool]:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().upper()
    if not s:
        return None
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    return None


def resolve_headers(headers: List, overrides: Optional[Dict[str, str]] = None) -> Dict[str, int]:
    normed = [_norm(h) for h in headers]
    found: Dict[str, int] = {}
    overrides = overrides or {}
    for field, aliases in HEADER_ALIASES.items():
        cands = [overrides[field]] if field in overrides else aliases
        for cand in cands:
            n = _norm(cand)
            if n in normed:
                found[field] = normed.index(n)
                break
    missing = [f for f in REQUIRED if f not in found]
    if missing:
        raise ValueError(
            f"필수 헤더를 못 찾음: {missing}. 실제 헤더: {headers}. "
            f"config.json 의 \"columns\" 로 지정하세요."
        )
    return found


def _rows_from_xlsx(path: str, sheet: Optional[str], header_row: int) -> Iterable[List]:
    try:
        from openpyxl import load_workbook
    except ImportError as e:  # pragma: no cover
        raise SystemExit("엑셀을 읽으려면 openpyxl 이 필요합니다: pip install openpyxl") from e
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if i < header_row:
            continue
        yield list(row)
    wb.close()


def _rows_from_csv(path: str, header_row: int, encoding: str) -> Iterable[List]:
    with open(path, newline="", encoding=encoding) as f:
        for i, row in enumerate(csv.reader(f), start=1):
            if i < header_row:
                continue
            yield row


def read_tables(path: str, sheet: Optional[str] = None, header_row: int = 1,
                column_overrides: Optional[Dict[str, str]] = None,
                encoding: str = "utf-8-sig",
                only_tables: Optional[List[str]] = None) -> List[Table]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        rows = _rows_from_xlsx(path, sheet, header_row)
    elif ext in (".csv", ".txt"):
        rows = _rows_from_csv(path, header_row, encoding)
    else:
        raise ValueError(f"지원하지 않는 파일 형식: {ext} (.xlsx/.xlsm/.csv 가능, .xls 는 xlsx 로 저장 후 사용)")

    it = iter(rows)
    headers = next(it)
    idx = resolve_headers(headers, column_overrides)

    def get(row, field):
        i = idx.get(field)
        if i is None or i >= len(row):
            return None
        v = row[i]
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    only = {t.upper() for t in only_tables} if only_tables else None
    tables: "OrderedDict[tuple, Table]" = OrderedDict()
    last_table = None
    last_schema = None
    for offset, row in enumerate(it):
        row_no = header_row + 1 + offset
        if row is None or all(v is None or str(v).strip() == "" for v in row):
            continue
        tname = get(row, "table")
        schema = get(row, "schema")
        if tname is None:
            tname = last_table
            schema = schema if schema is not None else last_schema
        cname = get(row, "column")
        ctype = get(row, "type")
        if tname is None or cname is None:
            continue
        last_table, last_schema = str(tname), (str(schema) if schema is not None else None)
        if only and last_table.upper() not in only:
            continue
        if ctype is None:
            raise ValueError(f"{row_no}행: {tname}.{cname} 데이터타입이 비어 있음")
        prec_raw = get(row, "precision")
        is_max = isinstance(prec_raw, str) and prec_raw.strip().upper() == "MAX"
        nullable_v = _truthy(get(row, "nullable"))
        col = Column(
            name=str(cname),
            source_type=str(ctype),
            precision=None if is_max else to_int(prec_raw),
            scale=to_int(get(row, "scale")),
            is_pk=bool(_truthy(get(row, "pk"))),
            is_max=is_max,
            nullable=nullable_v,
            comment=(str(get(row, "comment")) if get(row, "comment") is not None else None),
            row_no=row_no,
        )
        key = (last_schema, last_table)
        if key not in tables:
            tables[key] = Table(name=last_table, schema=last_schema)
        tables[key].columns.append(col)
    return list(tables.values())
