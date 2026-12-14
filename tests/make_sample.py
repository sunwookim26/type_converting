"""테스트/데모용 가짜 메타데이터 엑셀 생성 (실제 고객사 정보 아님).

python tests/make_sample.py samples/sample_mssql.xlsx
"""
import os
import sys

HEADER = ["Schema", "Table", "Column", "Data Type", "Max Length", "Precision", "Scale", "PK(Y/N)"]

MSSQL_ROWS = [
    ["dbo", "TB_ORDER", "ORDER_ID", "bigint", None, 19, 0, "Y"],
    ["dbo", "TB_ORDER", "ORDER_NO", "varchar", 20, None, None, "Y"],
    ["dbo", "TB_ORDER", "CUST_NM", "nvarchar", 100, None, None, "N"],
    ["dbo", "TB_ORDER", "MEMO", "nvarchar", -1, None, None, "N"],           # nvarchar(max)
    ["dbo", "TB_ORDER", "AMT", "decimal", None, 18, 2, "N"],
    ["dbo", "TB_ORDER", "FEE", "money", None, None, None, "N"],
    ["dbo", "TB_ORDER", "USE_YN", "bit", None, None, None, "N"],
    ["dbo", "TB_ORDER", "QTY", "tinyint", None, None, None, "N"],
    ["dbo", "TB_ORDER", "ORDER_DT", "datetime2", None, 27, 7, "N"],         # sys.columns 형식
    ["dbo", "TB_ORDER", "REG_DTM", "datetime", None, None, None, "N"],
    ["dbo", "TB_ORDER", "TZ_DTM", "datetimeoffset", None, None, None, "N"],
    ["dbo", "TB_ORDER", "ROW_GUID", "uniqueidentifier", None, None, None, "N"],
    ["dbo", "TB_ORDER", "ROW_VER", "timestamp", None, None, None, "N"],
    ["dbo", "TB_ORDER", "Order", "int", None, None, None, "N"],             # 예약어
    ["dbo", "TB_ORDER", "NO_TYPE_COL", None, None, None, None, "N"],        # Data Type 없음 → 컬럼 제외
    ["dbo", "TB_CODE", "CD", "char", 3, None, None, "Y"],
    ["dbo", "TB_CODE", "CD_NM", "nvarchar(200)", None, None, None, "N"],    # 타입에 길이가 같이 적힌 경우
    ["dbo", "TB_CODE", "SORT_SEQ", "numeric", None, 5, 0, "N"],
    ["dbo", "TB_CODE", "XML_DATA", "xml", None, None, None, "N"],
    ["dbo", "TB_CODE", "WEIRD", "cursor_type", None, None, None, "N"],      # 매핑 없는 타입
    ["dbo", "TB_EMPTY", "A", None, None, None, None, "N"],                  # 모든 컬럼 Data Type 없음 → 테이블 제외
    ["dbo", "TB_EMPTY", "B", None, None, None, None, "N"],
    ["dbo", None, "ORPHAN", "int", None, None, None, "N"],                  # Table 없음 → 행 제외
    ["dbo", "TB_CODE", None, "int", None, None, None, "N"],                 # Column 없음 → 행 제외
]


def build(path: str, rows=None) -> str:
    from openpyxl import Workbook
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
