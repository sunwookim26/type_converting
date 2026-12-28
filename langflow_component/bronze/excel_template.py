"""Bronze 설계 엑셀 읽기 컴포넌트 템플릿 (개발용). tools/build_bronze_component.py 가 01_Bronze_ExcelReader.py 를 만든다."""
from langflow.custom import Component
from langflow.io import FileInput, MessageTextInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message

# --- BEGIN DEV IMPORT ---
import os

from bronzeddl.excel import COLUMN_SHEET, MAPPING_SHEET, OUT_HEADERS, TABLE_SHEET, read_design  # noqa: F401
# --- END DEV IMPORT ---


class BronzeExcelReader(Component):
    display_name = "Bronze 설계 엑셀 읽기"
    description = ("Bronze 설계 엑셀 템플릿의 '칼럼정의'·'테이블정의'·'매핑정의' 시트를 읽어 표 하나로 합친다. "
                   "스키마는 테이블정의의 주제영역(대)를 영문으로 바꾼 것, COMMENT 는 매핑정의의 원천테이블.원천칼럼을 쓴다.")
    icon = "file-spreadsheet"
    name = "BronzeExcelReader"

    inputs = [
        FileInput(name="excel_file", display_name="설계 엑셀 파일", file_types=["xlsx"], required=True,
                  info="템플릿 원본 .xlsx 를 그대로 올림. 모든 시트는 1행 헤더, 2행부터 데이터"),
        MessageTextInput(name="column_sheet", display_name="칼럼 시트 이름", value=COLUMN_SHEET, advanced=True),
        MessageTextInput(name="table_sheet", display_name="테이블 시트 이름", value=TABLE_SHEET, advanced=True),
        MessageTextInput(name="mapping_sheet", display_name="매핑 시트 이름", value=MAPPING_SHEET, advanced=True),
    ]

    outputs = [
        Output(display_name="설계 데이터", name="design", method="build_design"),
        Output(display_name="읽기 결과", name="report", method="build_report"),
    ]

    def _read(self):
        path = getattr(self, "excel_file", "")
        if isinstance(path, (list, tuple)):
            path = path[0] if path else ""
        path = str(path or "").strip()
        if not path:
            raise ValueError("설계 엑셀 파일(.xlsx)을 올려 주세요.")
        if not os.path.exists(path):                       # Langflow 버전에 따라 저장소 기준 경로로 들어옴
            for resolve in ("get_full_path", "resolve_path"):
                try:
                    full = str(getattr(self, resolve)(path))
                except Exception:                          # noqa: BLE001
                    continue
                if os.path.exists(full):
                    path = full
                    break
        rows, report = read_design(path, (getattr(self, "column_sheet", "") or "").strip(),
                                   (getattr(self, "table_sheet", "") or "").strip(),
                                   (getattr(self, "mapping_sheet", "") or "").strip())
        self.status = report
        return rows, report

    def build_design(self) -> DataFrame:
        rows, _ = self._read()
        return DataFrame([{h: r[h] for h in OUT_HEADERS} for r in rows])

    def build_report(self) -> Message:
        return Message(text=self._read()[1])
