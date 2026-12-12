"""CLI.

예)
  python -m ddlconv -i meta.xlsx -s mssql --catalog iceberg_data --schema landing -o out
  python -m ddlconv -i meta.xlsx -s oracle --sheet ORA_META --target spark -o out
  python -m ddlconv --list-sources
  python -m ddlconv -c config.json            # 옵션을 설정 파일로
"""
from __future__ import annotations

import argparse
import json
import sys

from .converter import convert_tables, write_outputs
from .mappings import SOURCES, resolve_source
from .reader import read_tables
from .targets import TARGETS
from .targets.presto_iceberg import Options


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ddlconv", description="원천 테이블/컬럼 메타데이터(엑셀) → 원천 DDL + Iceberg DDL")
    p.add_argument("-c", "--config", help="설정 JSON 파일 (CLI 옵션이 우선)")
    p.add_argument("-i", "--input", help="메타데이터 엑셀(.xlsx) 또는 CSV")
    p.add_argument("--sheet", help="시트 이름 (기본: 첫 시트)")
    p.add_argument("--header-row", type=int, help="헤더 행 번호 (기본 1)")
    p.add_argument("-s", "--source", help=f"원천 종류: {', '.join(SOURCES)}")
    p.add_argument("-t", "--target", choices=list(TARGETS), help="타겟 엔진 (기본 presto)")
    p.add_argument("--catalog", help="Iceberg 카탈로그 이름 (watsonx.data catalog)")
    p.add_argument("--schema", help="타겟 스키마 이름")
    p.add_argument("--table-prefix", help="타겟 테이블명 접두어 (예: lz_ora_)")
    p.add_argument("--tables", help="일부 테이블만: 콤마 구분")
    p.add_argument("--keep-case", action="store_true", help="이름을 소문자로 바꾸지 않음")
    p.add_argument("--sanitize", action="store_true", help="이름의 특수문자/한글을 _ 로 치환")
    p.add_argument("--format", dest="file_format", help="파일 포맷 (기본 PARQUET)")
    p.add_argument("--prop", action="append", default=[], metavar="KEY=VALUE",
                   help="추가 테이블 속성 (여러 번 가능). 예: --prop location=s3a://bucket/path")
    p.add_argument("--comment-source-type", action="store_true", help="컬럼 COMMENT 에 원천 타입 기록")
    p.add_argument("--time-as", choices=["time", "varchar"], help="TIME 타입 처리 (presto)")
    p.add_argument("--tz-as", choices=["timestamp with time zone", "timestamp"],
                   help="타임존 포함 timestamp 처리 (presto)")
    p.add_argument("--no-if-not-exists", action="store_true")
    p.add_argument("--split", action="store_true", help="테이블별 파일로 출력")
    p.add_argument("-o", "--out", help="출력 폴더 (기본 ./out)")
    p.add_argument("--list-sources", action="store_true", help="지원 원천 목록 출력")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_sources:
        for name, mod in SOURCES.items():
            print(f"{name:10s} {mod.DESCRIPTION}")
        return 0

    cfg = {}
    if args.config:
        with open(args.config, encoding="utf-8") as f:
            cfg = json.load(f)

    def pick(name, default=None):
        v = getattr(args, name, None)
        if v not in (None, False, [], ""):
            return v
        return cfg.get(name, default)

    input_path = pick("input")
    source = pick("source")
    if not input_path or not source:
        print("--input 과 --source 는 필수입니다 (또는 config.json 에 지정).", file=sys.stderr)
        return 2
    source = resolve_source(source)
    target = pick("target", "presto")

    props = dict(cfg.get("table_properties", {}))
    for kv in args.prop:
        if "=" not in kv:
            print(f"--prop 형식 오류: {kv}", file=sys.stderr)
            return 2
        k, v = kv.split("=", 1)
        props[k.strip()] = v.strip()

    opt = Options(
        catalog=pick("catalog"),
        schema=pick("schema"),
        table_prefix=pick("table_prefix", "") or "",
        lowercase=not (args.keep_case or cfg.get("keep_case", False)),
        sanitize=bool(pick("sanitize", False)),
        if_not_exists=not (args.no_if_not_exists or cfg.get("no_if_not_exists", False)),
        file_format=pick("file_format", "PARQUET"),
        table_properties=props,
        comment_source_type=bool(pick("comment_source_type", False)),
        time_as=pick("time_as", "time"),
        tz_as=pick("tz_as", "timestamp with time zone"),
    )

    only = pick("tables")
    if isinstance(only, str):
        only = [t.strip() for t in only.split(",") if t.strip()]

    tables = read_tables(
        input_path,
        sheet=pick("sheet"),
        header_row=int(pick("header_row", 1)),
        column_overrides=cfg.get("columns"),
        only_tables=only,
    )
    if not tables:
        print("읽은 테이블이 없습니다. 시트/헤더를 확인하세요.", file=sys.stderr)
        return 1

    res = convert_tables(tables, source, target, opt)
    files = write_outputs(res, pick("out", "out"), split=bool(pick("split", False)))
    ncols = sum(len(t.columns) for t in tables)
    print(f"원천={source} 타겟={target} 테이블 {len(tables)}개 / 컬럼 {ncols}개 변환")
    print(f"확인 필요 컬럼: {res.warning_count}개 (리포트 '확인사항' 컬럼 참고)")
    for f in files:
        print(f"  - {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
