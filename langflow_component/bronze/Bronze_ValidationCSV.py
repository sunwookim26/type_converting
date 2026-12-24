"""Bronze 검증 결과 CSV 저장  (Langflow 커스텀 컴포넌트, 이 파일 그대로 붙여 넣기)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고 Check & Save.
연결  : Bronze 데이터타입 검증의 '문제 목록' → 이 컴포넌트의 '문제 목록'
저장  : Langflow 가 돌아가는 PC 의 폴더 (기본: 내 PC 의 Downloads/langflow_ddl)
결과  : 테이블, 컬럼, 오류사유 3열 CSV (엑셀에서 한글이 안 깨지게 UTF-8 BOM)
"""
import csv
import io
import math
import os
import re
from datetime import datetime

from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, MessageTextInput, Output
from langflow.schema.message import Message

DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Downloads", "langflow_ddl")
LEVELS = ("오류", "경고")          # CSV 에 넣는 수준 (참고는 제외)


def _text(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def _rows(item) -> list:
    """DataFrame / Data 리스트 → dict 목록"""
    if item is None:
        return []
    if isinstance(item, (list, tuple)):
        out = []
        for x in item:
            out.extend(_rows(x))
        return out
    if hasattr(item, "to_dict") and hasattr(item, "columns"):
        return item.to_dict(orient="records")
    data = item if isinstance(item, dict) else getattr(item, "data", None)
    return [data] if isinstance(data, dict) else []


def to_csv_rows(issue_rows) -> list:
    """문제 목록(수준, 행, 테이블, 컬럼, 입력값, 내용) → [테이블, 컬럼, 오류사유]. 오류 → 경고 순."""
    out = []
    for level in LEVELS:
        for r in issue_rows:
            if _text(r.get("수준")) != level:
                continue
            table = _text(r.get("테이블"))
            table = table.rsplit(".", 1)[-1] if table else ""        # 스키마 제외
            reason = _text(r.get("내용"))
            if level != "오류":
                reason = f"[{level}] {reason}"
            out.append([table, _text(r.get("컬럼")), reason])
    return out


def _safe_name(name: str, default: str) -> str:
    name = (name or "").strip() or default
    return re.sub(r'[\\/:*?"<>|]+', "_", name)


class BronzeValidationCSV(Component):
    display_name = "Bronze 검증 결과 CSV"
    description = "Bronze 데이터타입 검증의 '문제 목록'을 테이블, 컬럼, 오류사유 3열 CSV 로 저장한다 (오류·경고)."
    icon = "file-spreadsheet"
    name = "BronzeValidationCSV"

    inputs = [
        HandleInput(name="issues", display_name="문제 목록", input_types=["DataFrame", "Data"], is_list=True,
                    required=True, info="Bronze 데이터타입 검증의 '문제 목록' 출력을 연결"),
        MessageTextInput(name="folder", display_name="저장 폴더", value=DEFAULT_FOLDER,
                         info="Langflow 가 돌아가는 PC 기준 경로. 없으면 만듦. 예) C:\\work\\bronze"),
        MessageTextInput(name="file_name", display_name="파일 이름", value="bronze_validation.csv"),
        BoolInput(name="add_timestamp", display_name="파일 이름에 날짜·시간 붙이기", value=True,
                  info="켜면 bronze_validation_20261224_1030.csv 처럼 저장 (덮어쓰기 방지)"),
    ]

    outputs = [
        Output(display_name="저장 결과", name="result", method="save"),
    ]

    def save(self) -> Message:
        rows = to_csv_rows(_rows(self.issues))

        folder = os.path.expanduser((getattr(self, "folder", "") or DEFAULT_FOLDER).strip().strip('"'))
        os.makedirs(folder, exist_ok=True)
        base, _ = os.path.splitext(_safe_name(getattr(self, "file_name", ""), "bronze_validation.csv"))
        if getattr(self, "add_timestamp", True):
            base += datetime.now().strftime("_%Y%m%d_%H%M%S")
        path = os.path.join(folder, base + ".csv")

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["테이블", "컬럼", "오류사유"])
        w.writerows(rows)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:       # utf-8-sig: 엑셀에서 한글 안 깨짐
            f.write(buf.getvalue())

        n_err = sum(1 for r in rows if not r[2].startswith("["))
        msg = f"저장 완료: {path}\n오류 {n_err}건, 경고 {len(rows) - n_err}건"
        if not rows:
            msg += " (문제 없음, 헤더만 저장)"
        self.status = os.path.basename(path)
        return Message(text=msg)
