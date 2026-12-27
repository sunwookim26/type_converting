"""개발용 템플릿. Langflow 에 붙여 넣을 파일은 `python tools/build_bronze_component.py` 가 만드는 Bronze_Validator.py"""
from langflow.custom import Component
from langflow.io import HandleInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
from bronzeddl.core import parse_table_text, resolve_headers, validate_rows  # noqa: F401
from langflow_component.bronze.common_template import collect_rows  # noqa: F401
# --- END DEV IMPORT ---


class BronzeTypeValidator(Component):
    display_name = "Bronze 데이터타입 검증"
    description = ("Bronze 논리설계 엑셀(Schema·Table·Column·Sort·DataType·Length·Precision·Scale·Nullable)이 "
                   "Presto Iceberg 타입·이름 규칙에 맞는지 검증한다. 검증 결과 텍스트와 문제 목록 표를 낸다.")
    icon = "list-checks"
    name = "BronzeTypeValidator"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="설계 엑셀",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="'Bronze 설계 엑셀 읽기' 의 설계 데이터 (또는 Read File 결과). 1행 헤더: Schema, Table, Column, Sort, PK_YN, FK_YN, Nullable, DataType, Length, Precision, Scale",
        ),
    ]

    outputs = [
        Output(display_name="검증 결과", name="report", method="build_report"),
        Output(display_name="문제 목록", name="issues", method="build_issues"),
    ]

    def _validate(self):
        res = validate_rows(collect_rows(self.metadata), require_schema=True, audit_columns=True)   # DDL 과 같은 기준
        self.status = res.header_error or res.summary()
        return res

    def build_report(self) -> Message:
        return Message(text=self._validate().report_text())

    def build_issues(self) -> DataFrame:
        rows = self._validate().issue_rows()
        return DataFrame(rows if rows else [{"수준": "", "행": "", "테이블": "", "컬럼": "", "입력값": "",
                                             "내용": "문제 없음"}])
