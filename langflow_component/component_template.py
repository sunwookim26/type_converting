"""Langflow 커스텀 컴포넌트: 원천 메타데이터 → 원천 DDL / Iceberg(Presto) DDL.

이 파일은 개발용 템플릿이다. Langflow 에 붙여 넣을 파일은
`python tools/build_langflow_component.py` 로 생성되는 원천 시스템별 `langflow_component/DDL_*.py`.
(아래 DEV IMPORT 구간이 ddlconv/core.py 내용으로 통째로 치환되어 단일 파일이 된다)
"""
import json

from langflow.custom import Component
from langflow.io import BoolInput, DropdownInput, HandleInput, MessageTextInput, MultilineInput, Output
from langflow.schema import Data, DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
from ddlconv.core import (  # noqa: F401
    RAW_CATALOG, SOURCE_SYSTEM_CODES, Options, system_schema, convert_rows, parse_properties, parse_table_text, resolve_headers,
    resolve_source,
)
# --- END DEV IMPORT ---


def _looks_like_dataframe(obj) -> bool:
    return hasattr(obj, "to_dict") and hasattr(obj, "columns") and hasattr(obj, "iterrows")


def _is_row_dict(d: dict) -> bool:
    try:
        resolve_headers(list(d.keys()))
        return True
    except ValueError:
        return False


def collect_rows(items) -> list:
    """Langflow 입력(DataFrame / Data / Message / 문자열, 단일 또는 리스트) → 행(dict) 목록."""
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        items = [items]
    rows = []
    for item in items:
        if item is None:
            continue
        if _looks_like_dataframe(item):                       # Langflow DataFrame(pandas)
            rows.extend(item.to_dict(orient="records"))
            continue
        if isinstance(item, (list, tuple)):
            rows.extend(collect_rows(list(item)))
            continue
        data = getattr(item, "data", None)
        if isinstance(item, dict):
            data = item
        if isinstance(data, dict) and data:                    # Data(행 하나) 또는 Data(text=표)
            if _is_row_dict(data):
                rows.append(dict(data))
                continue
            text = data.get("text") or data.get("content")
            if text:
                rows.extend(parse_table_text(str(text)))
                continue
        text = getattr(item, "text", None)
        if text is None and isinstance(item, str):
            text = item
        if text:                                               # Message / 문자열 (CSV, TSV, 마크다운 표)
            rows.extend(parse_table_text(str(text)))
    return rows


# 원천 시스템 (tools/build_langflow_component.py 가 시스템별 파일을 만들 때 채운다)
SOURCE_KEY = "__SOURCE_KEY__"          # 타입 매핑 규칙: mssql / oracle / db2 / mysql / veeva / sap_abap / maximo / salesforce
SOURCE_LABEL = "__SOURCE_LABEL__"      # 화면 표시용. 예) Oracle 11.2.0.4


class SourceToIcebergDDL__SUFFIX__(Component):
    display_name = "Iceberg DDL · __SOURCE_LABEL__"
    description = ("__SOURCE_LABEL__ 테이블/컬럼 메타데이터(Schema·Table·Column·Data Type·Max Length·"
                   "Precision·Scale·PK)를 받아 원천 DDL 과 Apache Iceberg(Presto) DDL 을 텍스트로 만든다.")
    icon = "database"
    name = "SourceToIcebergDDL__SUFFIX__"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="원천 메타데이터",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="엑셀 파싱 결과. 1행 헤더: Schema, Table, Column, Data Type, Max Length, Precision, Scale, PK(Y/N), Nullable(Y/N)",
        ),
        DropdownInput(name="schema_name", display_name="원천 시스템 (스키마)", options=SOURCE_SYSTEM_CODES,
                      value="", required=True,
                      info="선택한 시스템 코드가 소문자로 스키마가 됨. 예) BSCM → raw_iceberg.bscm.table_temp, LIMS 1.0 → lims1"),
        MessageTextInput(name="catalog", display_name="카탈로그", value=RAW_CATALOG, advanced=True,
                         info="raw 존 카탈로그 (프로젝트 고정값 raw_iceberg)"),
        MessageTextInput(name="table_prefix", display_name="테이블명 접두어", value="", advanced=True,
                         info="예) lz_ora_"),
        DropdownInput(name="target_engine", display_name="타겟 엔진", options=["presto", "spark"],
                      value="presto", advanced=True),
        DropdownInput(name="time_as", display_name="TIME 처리", options=["time", "varchar"],
                      value="time", advanced=True, info="Presto Iceberg 가 time 미지원이면 varchar"),
        DropdownInput(name="tz_as", display_name="타임존 timestamp 처리",
                      options=["timestamp with time zone", "timestamp"],
                      value="timestamp with time zone", advanced=True,
                      info="미지원이면 timestamp (추출 시 UTC 변환 필요)"),
        BoolInput(name="lowercase", display_name="이름 소문자 변환", value=True, advanced=True),
        BoolInput(name="sanitize", display_name="이름 정리(특수문자 → _)", value=False, advanced=True),
        BoolInput(name="if_not_exists", display_name="IF NOT EXISTS", value=True, advanced=True),
        BoolInput(name="comment_source_type", display_name="컬럼 COMMENT 에 원천 타입", value=True,
                  advanced=True),
        MessageTextInput(name="file_format", display_name="파일 포맷", value="PARQUET", advanced=True),
        MultilineInput(name="table_properties", display_name="추가 테이블 속성", value="", advanced=True,
                       info="한 줄에 key=value. 예) location=s3a://bucket/landing"),
        MultilineInput(name="header_mapping", display_name="헤더 매핑(JSON)", value="", advanced=True,
                       info='헤더 이름이 다를 때. 예) {"table": "TBL_NM", "column": "COL_NM", "type": "DATA_TYPE"}'),
        MessageTextInput(name="only_tables", display_name="대상 테이블(콤마 구분)", value="", advanced=True,
                         info="비우면 전체"),
        BoolInput(name="audit_columns", display_name="공통 적재 컬럼 추가", value=True, advanced=True,
                  info="Iceberg DDL 맨 뒤에 btch_id varchar, base_dt date, ld_dtm timestamp, src_sys_cd varchar"),
        BoolInput(name="partition_by_base_dt", display_name="base_dt 파티션", value=True, advanced=True,
                  info="Iceberg DDL 에 partitioning = ARRAY['base_dt'] 추가. "
                       "공통 적재 컬럼을 끄면 적용 안 됨. 추가 테이블 속성에 partitioning 을 쓰면 그 값이 우선"),
        BoolInput(name="fill_down_table", display_name="빈 Table 은 윗 행 이어쓰기", value=False, advanced=True,
                  info="엑셀에서 Table 셀을 병합한 경우에만 켜기. 끄면 Table 이 빈 행은 제외"),
    ]

    outputs = [
        Output(display_name="원천 DDL", name="source_ddl", method="build_source_ddl"),
        Output(display_name="Iceberg DDL", name="iceberg_ddl", method="build_iceberg_ddl"),
        Output(display_name="매핑 리포트", name="mapping_report", method="build_mapping_report"),
    ]

    def _schema(self) -> str:
        code = (getattr(self, "schema_name", "") or "").strip()
        if not code:
            raise ValueError("원천 시스템(스키마)을 선택하세요. 예) BSCM → raw_iceberg.bscm.<테이블>")
        return system_schema(code)

    def _convert(self):
        rows = collect_rows(self.metadata)
        if not rows:
            raise ValueError("메타데이터 행이 없습니다. 입력(엑셀 파싱 결과)을 확인하세요.")
        header_overrides = None
        if (self.header_mapping or "").strip():
            header_overrides = json.loads(self.header_mapping)
        only = [t.strip() for t in (self.only_tables or "").split(",") if t.strip()] or None
        opt = Options(
            catalog=(getattr(self, "catalog", RAW_CATALOG) or RAW_CATALOG).strip(),
            schema=self._schema(),
            table_prefix=(self.table_prefix or "").strip(),
            lowercase=bool(self.lowercase),
            sanitize=bool(self.sanitize),
            if_not_exists=bool(self.if_not_exists),
            file_format=(self.file_format or "PARQUET").strip(),
            table_properties=parse_properties(self.table_properties or ""),
            comment_source_type=bool(self.comment_source_type),
            time_as=self.time_as,
            tz_as=self.tz_as,
            audit_columns=bool(getattr(self, "audit_columns", True)),
            partition_by_base_dt=bool(getattr(self, "partition_by_base_dt", True)),
        )
        result = convert_rows(rows, resolve_source(SOURCE_KEY), opt, self.target_engine or "presto",
                              header_overrides=header_overrides, only_tables=only,
                              fill_down_table=bool(getattr(self, "fill_down_table", False)))
        self.status = result.summary()
        return result

    def build_source_ddl(self) -> Message:
        return Message(text=self._convert().source_sql())

    def build_iceberg_ddl(self) -> Message:
        return Message(text=self._convert().iceberg_sql())

    def build_mapping_report(self) -> DataFrame:
        return DataFrame(self._convert().report)
