"""Langflow 커스텀 컴포넌트: Iceberg(Presto) DDL 점검.

이 파일은 개발용 템플릿이다. Langflow 에 붙여 넣을 파일은
`python tools/build_langflow_component.py` 로 생성되는 `langflow_component/DDL_Checker.py`.
"""
from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
from ddlconv.checker import check  # noqa: F401
# --- END DEV IMPORT ---


def collect_text(items) -> str:
    """Message / Data / 문자열 (단일 또는 리스트) → DDL 텍스트."""
    if items is None:
        return ""
    if not isinstance(items, (list, tuple)):
        items = [items]
    out = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, str):
            out.append(item)
            continue
        text = getattr(item, "text", None)
        if text is None:
            data = getattr(item, "data", None)
            if isinstance(data, dict):
                text = data.get("text") or data.get("content")
        if text:
            out.append(str(text))
    return "\n".join(out)


class IcebergDDLChecker(Component):
    display_name = "Iceberg DDL 점검"
    description = ("Iceberg(Presto) DDL 텍스트를 점검한다: 테이블/컬럼 이름 중복, Iceberg 미지원 타입, "
                   "decimal 자릿수, 예약어·특수문자 이름, 공통 적재 컬럼, 구문 오류.")
    icon = "shield-check"
    name = "IcebergDDLChecker"

    inputs = [
        HandleInput(
            name="ddl",
            display_name="Iceberg DDL",
            input_types=["Message", "Data"],
            is_list=True,
            required=True,
            info="변환 컴포넌트의 'Iceberg DDL' 출력을 연결 (여러 개 연결 가능)",
        ),
        BoolInput(name="check_audit", display_name="공통 적재 컬럼 확인", value=True,
                  info="맨 뒤에 btch_id, base_dt, ld_dtm, src_sys_cd 가 순서대로 있는지"),
        BoolInput(name="show_info", display_name="참고 항목도 표시", value=True, advanced=True),
        BoolInput(name="drop_error_tables", display_name="오류 있는 테이블은 DDL 출력에서 제외", value=False,
                  advanced=True, info="켜면 'DDL' 출력에 오류가 없는 테이블만 남김"),
    ]

    outputs = [
        Output(display_name="점검 결과", name="check_report", method="build_report"),
        Output(display_name="점검 표", name="check_table", method="build_table"),
        Output(display_name="DDL", name="checked_ddl", method="build_ddl"),
    ]

    def _check(self):
        result = check(collect_text(self.ddl), check_audit=bool(self.check_audit))
        self.status = result.summary()
        return result

    def build_report(self) -> Message:
        return Message(text=self._check().report_text(show_info=bool(getattr(self, "show_info", True))))

    def build_table(self) -> DataFrame:
        rows = self._check().rows()
        return DataFrame(rows if rows else [{"수준": "", "테이블": "", "컬럼": "", "내용": "문제 없음"}])

    def build_ddl(self) -> Message:
        return Message(text=self._check().ddl(drop_error_tables=bool(getattr(self, "drop_error_tables", False))))
