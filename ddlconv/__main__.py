"""로컬 테스트용 CLI (Langflow 없이 엑셀/CSV 로 바로 돌려볼 때).

예)
  python -m ddlconv -i meta.xlsx -s mssql --catalog iceberg_data --schema landing -o out
  python -m ddlconv --list-sources
"""
import argparse
import csv
import os
import sys

from .core import SOURCES, Options, convert_rows, parse_properties, resolve_source


def read_rows(path, sheet=None, header_row=1):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise SystemExit("엑셀을 읽으려면 openpyxl 이 필요합니다: pip install openpyxl")
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        raw = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
    elif ext in (".csv", ".txt"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            raw = [r for r in csv.reader(f)]
    else:
        raise SystemExit(f"지원하지 않는 파일 형식: {ext}")
    raw = raw[header_row - 1:]
    header = [("" if h is None else str(h)).strip() for h in raw[0]]
    rows = []
    for r in raw[1:]:
        r = list(r) + [None] * (len(header) - len(r))
        rows.append({header[i]: r[i] for i in range(len(header)) if header[i]})
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(prog="ddlconv", description="원천 메타데이터 → 원천 DDL + Iceberg DDL")
    p.add_argument("-i", "--input", help="메타데이터 엑셀(.xlsx) 또는 CSV")
    p.add_argument("--sheet")
    p.add_argument("--header-row", type=int, default=1)
    p.add_argument("-s", "--source", help=f"원천 종류: {', '.join(SOURCES)}")
    p.add_argument("-t", "--target", choices=["presto", "spark"], default="presto")
    p.add_argument("--catalog")
    p.add_argument("--schema")
    p.add_argument("--table-prefix", default="")
    p.add_argument("--tables", help="일부 테이블만: 콤마 구분")
    p.add_argument("--fill-down", action="store_true", help="Table 이 빈 행은 윗 행 Table 이어쓰기 (병합 셀)")
    p.add_argument("--keep-case", action="store_true")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--format", dest="file_format", default="PARQUET")
    p.add_argument("--prop", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--no-comment-source-type", dest="comment_source_type", action="store_false",
                   help="컬럼 COMMENT 에 원천 타입을 넣지 않음 (기본: 넣음)")
    p.add_argument("--time-as", choices=["time", "varchar"], default="time")
    p.add_argument("--tz-as", choices=["timestamp with time zone", "timestamp"], default="timestamp with time zone")
    p.add_argument("--no-if-not-exists", action="store_true")
    p.add_argument("-o", "--out", default="out")
    p.add_argument("--list-sources", action="store_true")
    a = p.parse_args(argv)

    if a.list_sources:
        for name, (desc, *_rest) in SOURCES.items():
            print(f"{name:10s} {desc}")
        return 0
    if not a.input or not a.source:
        p.error("--input 과 --source 는 필수입니다")

    opt = Options(catalog=a.catalog, schema=a.schema, table_prefix=a.table_prefix,
                  lowercase=not a.keep_case, sanitize=a.sanitize, if_not_exists=not a.no_if_not_exists,
                  file_format=a.file_format, table_properties=parse_properties("\n".join(a.prop)),
                  comment_source_type=a.comment_source_type, time_as=a.time_as, tz_as=a.tz_as)
    only = [t.strip() for t in a.tables.split(",")] if a.tables else None
    res = convert_rows(read_rows(a.input, a.sheet, a.header_row), resolve_source(a.source), opt, a.target,
                       only_tables=only, fill_down_table=a.fill_down)

    os.makedirs(a.out, exist_ok=True)
    files = {"source_ddl.sql": res.source_sql(), "iceberg_ddl.sql": res.iceberg_sql()}
    for name, text in files.items():
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(a.out, "type_mapping_report.csv"), "w", encoding="utf-8-sig", newline="") as f:
        f.write(res.report_csv())
    print(res.summary())
    print(f"출력: {os.path.abspath(a.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
