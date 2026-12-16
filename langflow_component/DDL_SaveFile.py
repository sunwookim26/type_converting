"""DDL 파일 저장  (Langflow 커스텀 컴포넌트, 이 파일 그대로 붙여 넣기)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고 Check & Save.
연결  : 변환 컴포넌트의 'Iceberg DDL' (또는 '원천 DDL', 점검 컴포넌트의 '점검 결과'/'DDL') → '저장할 텍스트'
        (선택) 변환 컴포넌트의 '매핑 리포트' → '저장할 표' (엑셀에서 바로 열리는 CSV)
저장  : Langflow 가 돌아가는 PC 의 폴더 (기본: 내 PC 의 Downloads/langflow_ddl)
"""
import csv
import io
import os
import re
from datetime import datetime

from langflow.custom import Component
from langflow.io import BoolInput, HandleInput, MessageTextInput, MultilineInput, Output
from langflow.schema.message import Message

DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Downloads", "langflow_ddl")


def _safe_name(name: str, default: str) -> str:
    name = (name or "").strip() or default
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)          # Windows 에서 못 쓰는 문자
    return name


def _table_rows(item) -> list:
    """DataFrame / Data 리스트 → dict 목록"""
    if item is None:
        return []
    if isinstance(item, (list, tuple)):
        out = []
        for x in item:
            out.extend(_table_rows(x))
        return out
    if hasattr(item, "to_dict") and hasattr(item, "columns"):
        return item.to_dict(orient="records")
    data = getattr(item, "data", None)
    if isinstance(data, dict):
        return [data]
    if isinstance(item, dict):
        return [item]
    return []


class SaveDDLFile(Component):
    display_name = "DDL 파일 저장"
    description = "DDL 텍스트를 .sql 파일로, 표(매핑 리포트 등)를 CSV 로 내 PC 폴더에 저장한다."
    icon = "save"
    name = "SaveDDLFile"

    inputs = [
        MultilineInput(name="text", display_name="저장할 텍스트", input_types=["Message"], value="",
                       info="변환 컴포넌트의 'Iceberg DDL' 등을 연결"),
        MessageTextInput(name="folder", display_name="저장 폴더", value=DEFAULT_FOLDER,
                         info="Langflow 가 돌아가는 PC 기준 경로. 없으면 만듦. 예) C:\\work\\ddl"),
        MessageTextInput(name="file_name", display_name="파일 이름", value="iceberg_ddl.sql",
                         info="예) bscm_iceberg_ddl.sql"),
        BoolInput(name="add_timestamp", display_name="파일 이름에 날짜·시간 붙이기", value=True,
                  info="켜면 iceberg_ddl_20261216_1530.sql 처럼 저장 (덮어쓰기 방지)"),
        HandleInput(name="table", display_name="저장할 표 (선택)", input_types=["DataFrame", "Data"],
                    required=False, advanced=True, info="매핑 리포트 등을 연결하면 같은 이름의 .csv 로 저장"),
    ]

    outputs = [
        Output(display_name="저장 결과", name="result", method="save"),
    ]

    def _path(self, ext: str, stamp: str) -> str:
        folder = (getattr(self, "folder", "") or DEFAULT_FOLDER).strip().strip('"')
        folder = os.path.expanduser(folder)
        os.makedirs(folder, exist_ok=True)
        base, given_ext = os.path.splitext(_safe_name(getattr(self, "file_name", ""), "iceberg_ddl.sql"))
        if stamp:
            base = f"{base}_{stamp}"
        return os.path.join(folder, base + (ext or given_ext or ".sql"))

    def save(self) -> Message:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S") if getattr(self, "add_timestamp", True) else ""
        text = self.text
        if text is not None and not isinstance(text, str):
            text = getattr(text, "text", None) or str(text)
        saved = []

        if text and text.strip():
            path = self._path("", stamp)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text if text.endswith("\n") else text + "\n")
            n_tables = len(re.findall(r"(?im)^\s*CREATE\s+TABLE\b", text))
            saved.append(f"- {path}  ({len(text.splitlines())}줄, CREATE TABLE {n_tables}개)")

        rows = _table_rows(getattr(self, "table", None))
        if rows:
            path = self._path(".csv", stamp)
            headers = []
            for r in rows:
                for k in r.keys():
                    if k not in headers:
                        headers.append(k)
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=headers)
            w.writeheader()
            for r in rows:
                w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in headers})
            with open(path, "w", encoding="utf-8-sig", newline="") as f:   # utf-8-sig: 엑셀에서 한글 안 깨짐
                f.write(buf.getvalue())
            saved.append(f"- {path}  (표 {len(rows)}행)")

        if not saved:
            raise ValueError("저장할 내용이 없습니다. '저장할 텍스트' 또는 '저장할 표' 를 연결하세요.")
        self.status = "저장 완료: " + ", ".join(os.path.basename(s.split("  ")[0][2:]) for s in saved)
        return Message(text="저장 완료\n" + "\n".join(saved))
