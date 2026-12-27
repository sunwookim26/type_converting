"""개발용 템플릿. Langflow 에 붙여 넣을 파일은 `python tools/build_bronze_component.py` 가 만드는 02_Bronze_DDL.py"""
from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, MessageTextInput, MultilineInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
from bronzeddl.core import DDLOptions, build_ddl, parse_table_text, resolve_headers  # noqa: F401
from langflow_component.bronze.common_template import collect_rows, header_overrides  # noqa: F401
# --- END DEV IMPORT ---


class BronzeIcebergDDL(Component):
    display_name = "Bronze Iceberg DDL"
    description = ("Bronze 설계 데이터로 Iceberg(Presto) CREATE TABLE 문을 만든다. "
                   "시스템 컬럼 4개를 맨 앞에 넣고 Sort 순서로 컬럼을 놓는다. 검증을 같이 돌려 오류 테이블/컬럼은 제외한다.")
    icon = "table"
    name = "BronzeIcebergDDL"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="설계 데이터",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="'Bronze 설계 엑셀 읽기' 의 설계 데이터 (또는 Read File 결과)",
        ),
        MessageTextInput(name="catalog", display_name="카탈로그", value="",
                         info="watsonx.data Iceberg 카탈로그 이름 (비우면 생략)"),
        BoolInput(name="skip_error_tables", display_name="오류 있는 테이블은 제외", value=True,
                  info="타입·이름이 잘못된 컬럼이 있을 때. 끄면 그 컬럼만 빼고 생성 (주석으로 표시). 빈칸이 있는 컬럼은 이 옵션과 상관없이 그 컬럼만 뺌"),
        BoolInput(name="partition_by_base_dt", display_name="base_dt 파티션", value=True,
                  info="WITH 에 partitioning = ARRAY['base_dt'] 추가"),
        BoolInput(name="not_null", display_name="Nullable = N 이면 NOT NULL", value=False, advanced=True,
                  info="Presto Iceberg 의 NOT NULL 지원 여부를 확인한 뒤 켜기. 끄면 Nullable 은 DDL 에 반영 안 함"),
        BoolInput(name="column_comment", display_name="컬럼 COMMENT 추가", value=True, advanced=True),
        BoolInput(name="if_not_exists", display_name="IF NOT EXISTS", value=True, advanced=True),
        MessageTextInput(name="file_format", display_name="파일 포맷", value="PARQUET", advanced=True),
        MultilineInput(name="table_properties", display_name="추가 테이블 속성", value="", advanced=True,
                       info="한 줄에 key=value. 예) format_version=2. partitioning 을 적으면 base_dt 파티션 대신 사용"),
        MultilineInput(name="header_mapping", display_name="헤더 매핑(JSON)", value="", advanced=True,
                       info='헤더 이름이 다를 때. 예) {"table": "TBL_NM", "column": "COL_NM", "type": "TYPE"}'),
    ]

    outputs = [
        Output(display_name="DDL", name="ddl", method="build_sql"),
        Output(display_name="생성 결과", name="tables", method="build_tables"),
    ]

    def _build(self):
        opt = DDLOptions(
            catalog=getattr(self, "catalog", "") or "",
            if_not_exists=bool(getattr(self, "if_not_exists", True)),
            file_format=getattr(self, "file_format", "PARQUET") or "",
            table_properties=getattr(self, "table_properties", "") or "",
            skip_error_tables=bool(getattr(self, "skip_error_tables", True)),
            audit_columns=True,                     # 시스템 컬럼 4개는 항상 맨 앞에
            partition_by_base_dt=bool(getattr(self, "partition_by_base_dt", True)),
            require_schema=True,                    # 스키마는 엑셀의 Schema 열만 사용
            column_comment=bool(getattr(self, "column_comment", True)),
            not_null=bool(getattr(self, "not_null", False)),
        )
        res = build_ddl(collect_rows(self.metadata), opt, header_overrides(getattr(self, "header_mapping", "")))
        self.status = res.validation.header_error or res.summary()
        return res

    def build_sql(self) -> Message:
        res = self._build()
        if res.validation.header_error:
            return Message(text="-- " + res.validation.header_error)
        return Message(text=res.sql() or "-- 생성된 DDL 없음 (검증 결과 확인)")

    def build_tables(self) -> DataFrame:
        rows = self._build().table_rows()
        return DataFrame(rows if rows else [{"테이블": "", "컬럼 수": "", "결과": "없음"}])
