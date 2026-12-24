"""개발용 템플릿. Langflow 에 붙여 넣을 파일은 `python tools/build_bronze_component.py` 가 만드는 Bronze_Validator.py"""
from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, IntInput, MessageTextInput, MultilineInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
from bronzeddl.core import parse_table_text, resolve_headers, validate_rows  # noqa: F401
from langflow_component.bronze.common_template import collect_rows, header_overrides  # noqa: F401
# --- END DEV IMPORT ---


class BronzeTypeValidator(Component):
    display_name = "Bronze 데이터타입 검증"
    description = ("Bronze 논리설계 엑셀(Schema·Table·Column·Sort·DataType·Length·Precision·Scale·Nullable)이 Presto Iceberg 타입·이름 규칙에 "
                   "맞는지 검증한다. 결과 텍스트, 문제 목록 표, 정리된 데이터(다음 DDL 컴포넌트 입력)를 낸다.")
    icon = "list-checks"
    name = "BronzeTypeValidator"

    inputs = [
        HandleInput(
            name="metadata",
            display_name="설계 엑셀",
            input_types=["DataFrame", "Data", "Message"],
            is_list=True,
            required=True,
            info="Parse File 결과. 1행 헤더: Schema, Table, Column, Sort, PK_YN, FK_YN, Nullable, DataType, Length, Precision, Scale",
        ),
        MessageTextInput(name="default_schema", display_name="스키마", value="",
                         info="엑셀에 Schema 열이 없을 때 쓸 스키마 (예: bronze). 비우면 생략"),
        BoolInput(name="audit_columns", display_name="공통 적재 컬럼과 겹치는지 확인", value=False,
                  info="DDL 에서 btch_id, base_dt, ld_dtm, src_sys_cd 를 맨 앞에 붙일 때 켜기"),
        IntInput(name="stop_on_errors", display_name="오류 N건 이상이면 중단", value=0,
                 info="0 = 중단 안 함. 1 = 오류 1건이라도 있으면 이 노드에서 멈추고 뒤의 DDL 노드는 실행 안 됨"),
        BoolInput(name="show_info", display_name="참고 항목도 표시", value=True, advanced=True),
        MultilineInput(name="header_mapping", display_name="헤더 매핑(JSON)", value="", advanced=True,
                       info='헤더 이름이 다를 때. 예) {"table": "TBL_NM", "column": "COL_NM", "type": "TYPE"}'),
    ]

    outputs = [
        Output(display_name="검증 결과", name="report", method="build_report"),
        Output(display_name="문제 목록", name="issues", method="build_issues"),
        Output(display_name="정리된 데이터", name="clean_data", method="build_clean"),
    ]

    def _validate(self):
        res = validate_rows(collect_rows(self.metadata), header_overrides(getattr(self, "header_mapping", "")),
                            default_schema=getattr(self, "default_schema", "") or "",
                            audit_columns=bool(getattr(self, "audit_columns", False)))
        self.status = res.header_error or res.summary()
        return res

    def _stop_if_needed(self, res):
        try:
            limit = int(getattr(self, "stop_on_errors", 0) or 0)
        except (TypeError, ValueError):
            limit = 0
        n = res.count("오류")
        if limit > 0 and n >= limit:
            raise ValueError(f"검증 오류 {n}건 (기준 {limit}건 이상) → 중단\n" + res.error_brief())

    def build_report(self) -> Message:
        res = self._validate()
        self._stop_if_needed(res)
        return Message(text=res.report_text(show_info=bool(getattr(self, "show_info", True))))

    def build_issues(self) -> DataFrame:
        res = self._validate()
        self._stop_if_needed(res)
        rows = res.issue_rows()
        return DataFrame(rows if rows else [{"수준": "", "행": "", "테이블": "", "컬럼": "", "입력값": "",
                                             "내용": "문제 없음"}])

    def build_clean(self) -> DataFrame:
        res = self._validate()
        self._stop_if_needed(res)
        rows = res.clean_rows()
        return DataFrame(rows if rows else [{"Table": "", "Column": "", "DataType": ""}])
