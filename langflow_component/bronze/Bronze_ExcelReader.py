"""Bronze 설계 엑셀 읽기  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고
        Check & Save.
연결  : 이 컴포넌트에 엑셀을 올림 → 설계 데이터 출력을 'Bronze 데이터타입 검증', 'Bronze Iceberg DDL' 에 연결
출력  : 설계 데이터(표), 읽기 결과(텍스트)

수정은 bronzeddl/excel.py, langflow_component/bronze/*_template.py 에서 하고
`python tools/build_bronze_component.py` 로 다시 생성.
"""
from langflow.custom import Component
from langflow.io import FileInput, MessageTextInput, Output
from langflow.schema import DataFrame
from langflow.schema.message import Message


# ===================================================================================
# bronzeddl excel: Bronze 설계 엑셀 템플릿(시트 여러 개) → DDL 컴포넌트가 읽는 행(dict) 목록 하나
#
# - 모든 시트: 1행 = 헤더, 2행부터 데이터, 병합된 칸 없음
# - '칼럼정의' 의 컬럼에 '테이블정의' 의 주제영역(대)를 스키마로 붙인다 (테이블명(영문)으로 연결)
# ===================================================================================
import os
import re
import unicodedata

COLUMN_SHEET, TABLE_SHEET = "칼럼정의", "테이블정의"
# (출력 헤더, 엑셀 헤더). 엑셀에서는 앞의 LAST 열까지만 본다
COLUMN_FIELDS = [("Table", "테이블명(영문)"), ("Column", "칼럼명(영문)"), ("Sort", "속성순번"), ("PK_YN", "PK 여부"),
                 ("Nullable", "NULL 허용"), ("DataType", "데이터 타입"), ("Length", "길이"),
                 ("Precision", "정밀도"), ("Scale", "스케일")]
COLUMN_LAST = 13                      # A~M. N열부터는 읽지 않음
TABLE_FIELDS = [("Schema", "주제영역(대)"), ("Table", "테이블명(영문)")]
TABLE_LAST = 5                        # A~E
OUT_HEADERS = ["Schema"] + [f for f, _ in COLUMN_FIELDS]
HANGUL = re.compile("[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")


def _key(s):
    """시트·헤더 이름 비교용: 공백·줄바꿈·'_'·전각/반각·대소문자·칼럼/컬럼 차이를 무시"""
    s = unicodedata.normalize("NFKC", str(s if s is not None else ""))
    return re.sub(r"[\s_]", "", s).lower().replace("칼럼", "컬럼")


def _cell(v):
    """셀 값 → 문자열. 빈 칸은 '', 18.0 은 '18'"""
    if v is None:
        return ""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return str(v).strip()


def _open(path):
    import openpyxl
    if not os.path.exists(path):
        raise ValueError(f"엑셀 파일을 찾을 수 없습니다: {os.path.basename(path)} (파일을 다시 올려 주세요)")
    try:
        return openpyxl.load_workbook(path, data_only=True)
    except Exception as e:                                         # zip 이 아님(DRM·암호·.xls), 손상 등
        raise ValueError("엑셀 파일을 열 수 없습니다. 문서 보안(DRM)이나 암호가 걸렸거나 옛날 형식(.xls)이면 "
                         f"일반 .xlsx 로 다시 저장해서 올려 주세요. ({type(e).__name__})") from e


def _sheet_rows(wb, sheet, fields, last):
    """시트 → [{출력 헤더: 값}] (2행부터, 끝의 빈 행은 버림)"""
    name = next((n for n in wb.sheetnames if _key(n) == _key(sheet)), None)
    if name is None:
        raise ValueError(f"'{sheet}' 시트가 없습니다. 이 엑셀의 시트: {', '.join(wb.sheetnames)}")
    it = wb[name].iter_rows(min_row=1, max_col=last, values_only=True)
    header = list(next(it, ()))
    pos = {}
    for i, h in enumerate(header):
        pos.setdefault(_key(h), i)
    missing = [h for _, h in fields if _key(h) not in pos]
    if missing:
        got = ", ".join(_cell(h).replace("\n", " ") or "(빈칸)" for h in header) or "(없음)"
        raise ValueError(f"'{sheet}' 시트 1행에 헤더가 없습니다: {', '.join(missing)} / 읽은 1행: {got}")
    rows = [{f: _cell(r[pos[_key(h)]]) for f, h in fields} for r in it]
    while rows and not any(rows[-1].values()):
        rows.pop()
    return rows


def _names(names, limit=20):
    names = list(names)
    return f"{len(names)}개: " + ", ".join(names[:limit]) + (f" 외 {len(names) - limit}개" if len(names) > limit else "")


def read_design(path, column_sheet=COLUMN_SHEET, table_sheet=TABLE_SHEET):
    """엑셀 → (행 목록, 읽기 결과 텍스트). 시트나 헤더가 없으면 ValueError."""
    wb = _open(path)
    try:
        cols = _sheet_rows(wb, column_sheet or COLUMN_SHEET, COLUMN_FIELDS, COLUMN_LAST)
        tables = _sheet_rows(wb, table_sheet or TABLE_SHEET, TABLE_FIELDS, TABLE_LAST)
    finally:
        wb.close()
    if not cols:
        raise ValueError(f"'{column_sheet or COLUMN_SHEET}' 시트에 데이터가 없습니다 (2행부터 읽음).")

    schemas, spelling = {}, {}                                      # 테이블(소문자) → 주제영역(대) 목록 / 원래 표기
    for t in tables:
        if t["Table"]:
            k = t["Table"].lower()
            spelling.setdefault(k, t["Table"])
            found = schemas.setdefault(k, [])
            if t["Schema"] and t["Schema"] not in found:
                found.append(t["Schema"])

    rows, used = [], {}
    for c in cols:
        k = c["Table"].lower()
        if k:
            used.setdefault(k, c["Table"])
        found = schemas.get(k, [])
        row = {"Schema": found[0] if len(found) == 1 else ""}       # 둘 이상이면 어느 것인지 알 수 없어 비워 둠
        row.update(c)
        rows.append(row)

    n_cols = sum(1 for c in cols if c["Column"])
    lines = [f"엑셀 읽기 완료: 테이블 {len(used)}개 / 컬럼 {n_cols}개"]
    no_table = [n for k, n in used.items() if k not in schemas]
    no_schema = [n for k, n in used.items() if k in schemas and not schemas[k]]
    many = [f"{n}({' / '.join(schemas[k])})" for k, n in used.items() if len(schemas.get(k, [])) > 1]
    only_def = [n for k, n in spelling.items() if k not in used]
    hangul = sorted({schemas[k][0] for k in used if len(schemas.get(k, [])) == 1 and HANGUL.search(schemas[k][0])})
    if no_table or no_schema or many:
        lines += ["", "[확인 필요] 스키마를 정할 수 없어 DDL 에서 빠지는 테이블"]
        if no_table:
            lines.append(f"- 테이블정의 시트에 없음 {_names(no_table)}")
        if no_schema:
            lines.append(f"- 주제영역(대)가 비어 있음 {_names(no_schema)}")
        if many:
            lines.append(f"- 주제영역(대)가 서로 다르게 여러 번 적힘 {_names(many)}")
    if hangul or only_def:
        lines += ["", "[참고]"]
        if hangul:
            lines.append(f"- 한글이 들어간 스키마명 → 영문 선언 필요 {_names(hangul)}")
        if only_def:
            lines.append(f"- 테이블정의에만 있고 칼럼정의에 컬럼이 없음 {_names(only_def)}")
    return rows, "\n".join(lines)


class BronzeExcelReader(Component):
    display_name = "Bronze 설계 엑셀 읽기"
    description = ("Bronze 설계 엑셀 템플릿의 '칼럼정의'·'테이블정의' 시트를 읽어 표 하나로 합친다. "
                   "스키마는 테이블정의의 주제영역(대)를 쓴다.")
    icon = "file-spreadsheet"
    name = "BronzeExcelReader"

    inputs = [
        FileInput(name="excel_file", display_name="설계 엑셀 파일", file_types=["xlsx"], required=True,
                  info="템플릿 원본 .xlsx 를 그대로 올림. 모든 시트는 1행 헤더, 2행부터 데이터"),
        MessageTextInput(name="column_sheet", display_name="칼럼 시트 이름", value=COLUMN_SHEET, advanced=True),
        MessageTextInput(name="table_sheet", display_name="테이블 시트 이름", value=TABLE_SHEET, advanced=True),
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
                                   (getattr(self, "table_sheet", "") or "").strip())
        self.status = report
        return rows, report

    def build_design(self) -> DataFrame:
        rows, _ = self._read()
        return DataFrame([{h: r[h] for h in OUT_HEADERS} for r in rows])

    def build_report(self) -> Message:
        return Message(text=self._read()[1])
