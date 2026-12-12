"""테스트/데모용 가짜 메타데이터 엑셀 생성 (실제 고객사 정보 아님).

python tests/make_sample.py samples/sample_mssql.xlsx
"""
from __future__ import annotations

import os
import sys

from openpyxl import Workbook

HEADER = ["테이블명", "컬럼명", "데이터타입", "scale", "precision", "pk여부"]

MSSQL_ROWS = [
    ["TB_ORDER", "ORDER_ID", "bigint", None, None, "Y"],
    [None, "ORDER_NO", "varchar", None, 20, "Y"],          # 테이블명 비움(병합 셀 가정)
    [None, "CUST_NM", "nvarchar", None, 100, None],
    [None, "MEMO", "nvarchar", None, -1, None],             # nvarchar(max)
    [None, "AMT", "decimal", 2, 18, None],
    [None, "FEE", "money", None, None, None],
    [None, "USE_YN", "bit", None, None, None],
    [None, "QTY", "tinyint", None, None, None],
    [None, "ORDER_DT", "datetime2", None, 7, None],
    [None, "REG_DTM", "datetime", None, None, None],
    [None, "TZ_DTM", "datetimeoffset", None, None, None],
    [None, "ROW_GUID", "uniqueidentifier", None, None, None],
    [None, "ROW_VER", "timestamp", None, None, None],
    [None, "Order", "int", None, None, None],               # 예약어
    ["TB_CODE", "CD", "char", None, 3, "Y"],
    [None, "CD_NM", "nvarchar(200)", None, None, None],     # 타입에 길이가 같이 적힌 경우
    [None, "SORT_SEQ", "numeric", 0, 5, None],
    [None, "XML_DATA", "xml", None, None, None],
    [None, "WEIRD", "cursor_type", None, None, None],       # 매핑 없는 타입
]


def build(path: str, rows=None) -> str:
    rows = rows or MSSQL_ROWS
    wb = Workbook()
    ws = wb.active
    ws.title = "META"
    ws.append(HEADER)
    for r in rows:
        ws.append(r)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "samples/sample_mssql.xlsx"))
