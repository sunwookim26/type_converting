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
# - 모든 시트: 1행 = 헤더, 2행부터 데이터. 세로로 병합된 칸은 병합된 모든 행에 같은 값이 있는 것으로 읽는다
# - '칼럼정의' 의 컬럼에 '테이블정의' 의 주제영역(대)를 스키마로 붙인다 (테이블명(영문)으로 연결).
#   주제영역(대)는 아래 SUBJECT_SCHEMA 의 한글과 완전히 같아야 하고, 옆의 영문이 스키마가 된다
# - '칼럼정의' A열의 테이블명(한글)은 테이블 COMMENT 의 PK 앞에 들어간다. 없어도 DDL 은 만든다
# - '매핑정의' 의 원천테이블.원천칼럼을 COMMENT 로 붙인다 (테이블명·칼럼명(영문)으로 연결). 원천칼럼이 비면 '원천없음-{변환 설명}'
# ===================================================================================
import os
import re
import unicodedata

COLUMN_SHEET, TABLE_SHEET, MAPPING_SHEET = "칼럼정의", "테이블정의", "매핑정의"
# (출력 헤더, 엑셀 헤더). 엑셀에서는 앞의 LAST 열까지만 본다
COLUMN_FIELDS = [("Table", "테이블명(영문)"), ("Column", "칼럼명(영문)"), ("Sort", "속성순번"), ("PK_YN", "PK 여부"),
                 ("Nullable", "NULL 허용"), ("DataType", "데이터 타입"), ("Length", "길이"),
                 ("Precision", "정밀도"), ("Scale", "스케일")]
TABLE_KO = "테이블한글명"               # 테이블명(한글). 헤더나 값이 없어도 오류로 보지 않음
COLUMN_OPTIONAL = [(TABLE_KO, "테이블명(한글)")]
COLUMN_LAST = 13                      # A~M. N열부터는 읽지 않음
TABLE_FIELDS = [("Schema", "주제영역(대)"), ("Table", "테이블명(영문)")]
TABLE_LAST = 5                        # A~E
# 매핑정의는 헤더 이름으로 먼저 찾고, 없으면 셋째 값(열 위치)으로 읽는다
MAPPING_FIELDS = [("Table", "테이블명(영문)", "B"), ("Column", "칼럼명(영문)", "E"), ("SrcTable", "원천테이블", "Q"),
                  ("SrcColumn", "원천칼럼(복수 허용)", "R"), ("Desc", "변환 설명", "S")]
MAPPING_LAST = 19                     # A~S
NO_SOURCE = "원천없음"                 # 원천칼럼이 비어 있을 때의 COMMENT: 원천없음-{변환 설명}
# 주제영역(대) → 스키마. 띄어쓰기까지 완전히 같아야 한다. 주제영역을 추가하거나 바꿀 때는 여기만 고친다
SUBJECT_SCHEMA = {
    "공통 마스터": "mst",
    "제품 개발": "dev",
    "제품 제조": "mfg",
    "품질 관리": "qms",
    "자산 관리": "asst",
    "자재 관리": "mat",
    "영업 배송": "sld",
    "재무 회계": "fin",
}
# 스키마를 정할 수 없는 이유 (DDL 맨 위 주석에 그대로 나감)
BLANK_SCHEMA, UNMAPPED_SCHEMA, UNKNOWN_SUBJECT = "스키마명 없음", "맵핑된 스키마명 없음", "존재하지 않는 주제영역"
OUT_HEADERS = ["Schema"] + [f for f, _ in COLUMN_FIELDS] + ["Comment", TABLE_KO, "스키마 비고"]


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


def _merged_values(ws):
    """세로로 병합된 칸 → {(행, 열 번호 0부터): 첫 칸의 값}. 엑셀은 병합하면 첫 칸에만 값을 남긴다."""
    out = {}
    for rng in ws.merged_cells.ranges:
        if rng.min_row >= 2 and rng.max_row > rng.min_row:           # 헤더(1행)와 가로 병합은 그대로 둠
            value = ws.cell(rng.min_row, rng.min_col).value
            for row in range(rng.min_row + 1, rng.max_row + 1):
                out[(row, rng.min_col - 1)] = value
    return out


def _sheet_rows(wb, sheet, fields, last, notes=None, optional=()):
    """시트 → [{출력 헤더: 값}] (2행부터, 끝의 빈 행은 버림). 열 위치로 읽은 헤더는 notes 에 남긴다.
    optional 은 없어도 되는 열. 다른 칸이 모두 빈 행에서는 빈 값으로 둔다."""
    name = next((n for n in wb.sheetnames if _key(n) == _key(sheet)), None)
    if name is None:
        raise ValueError(f"'{sheet}' 시트가 없습니다. 이 엑셀의 시트: {', '.join(wb.sheetnames)}")
    merged = _merged_values(wb[name])
    it = wb[name].iter_rows(min_row=1, max_col=last, values_only=True)
    header = list(next(it, ()))
    pos = {}
    for i, h in enumerate(header):
        pos.setdefault(_key(h), i)
    index, missing = {}, []
    for f, h, *letter in fields:
        i = pos.get(_key(h))
        if i is not None and letter and i != ord(letter[0]) - ord("A"):
            notes.append(f"{name} '{h}' 를 {letter[0]}열이 아니라 {chr(ord('A') + i)}열에서 읽음")
        if i is None and letter:
            i = ord(letter[0]) - ord("A")
            if i < len(header) and _cell(header[i]):
                notes.append(f"{name} {letter[0]}열 헤더가 '{_cell(header[i])}' 라서 '{h}' 대신 위치로 읽음")
            else:
                i = None
        if i is None:
            missing.append(h)
        index[f] = i
    if missing:
        got = ", ".join(_cell(h).replace("\n", " ") or "(빈칸)" for h in header) or "(없음)"
        raise ValueError(f"'{sheet}' 시트 1행에 헤더가 없습니다: {', '.join(missing)} / 읽은 1행: {got}")
    extra = {f: pos.get(_key(h)) for f, h in optional}
    rows = []
    for no, r in enumerate(it, 2):
        row = {f: _cell(merged.get((no, i), r[i])) for f, i in index.items()}
        used = any(row.values())
        row.update({f: _cell(merged.get((no, i), r[i])) if used and i is not None else "" for f, i in extra.items()})
        rows.append(row)
    while rows and not any(rows[-1].values()):
        rows.pop()
    return rows


def _names(names, limit=20):
    names = list(names)
    return f"{len(names)}개: " + ", ".join(names[:limit]) + (f" 외 {len(names) - limit}개" if len(names) > limit else "")


def _shown(subject):
    """주제영역 표시용. 칸 안의 줄바꿈은 눈에 보이게 \\n 으로"""
    return re.sub(r"\r?\n", r"\\n", subject)


def _one_line(s):
    """여러 줄로 적힌 칸 → 'A, B'"""
    return ", ".join(x.strip().rstrip(",").strip() for x in s.splitlines() if x.strip())


def _comments(mapping):
    """매핑정의 → ({(테이블, 컬럼) 소문자: COMMENT}, {키: 원래 표기}, 원천테이블이 빈 컬럼, 변환 설명도 빈 컬럼)"""
    found, spelling, no_src_table, no_desc = {}, {}, [], []
    for m in mapping:
        if not m["Table"] or not m["Column"]:
            continue
        k = (m["Table"].lower(), m["Column"].lower())
        spelling.setdefault(k, f"{m['Table']}.{m['Column']}")
        src_t, src_c = _one_line(m["SrcTable"]), _one_line(m["SrcColumn"])
        if not src_c:
            desc = " ".join(m["Desc"].split())
            text = f"{NO_SOURCE}-{desc}" if desc else NO_SOURCE
            if not desc:
                no_desc.append(spelling[k])
        elif src_t:
            text = f"{src_t}.{src_c}"
        else:
            text = src_c
            no_src_table.append(spelling[k])
        if text not in found.setdefault(k, []):                     # 원천마다 한 행씩 적었으면 모두 이어 붙임
            found[k].append(text)
    return {k: ", ".join(v) for k, v in found.items()}, spelling, no_src_table, no_desc


def read_design(path, column_sheet=COLUMN_SHEET, table_sheet=TABLE_SHEET, mapping_sheet=MAPPING_SHEET):
    """엑셀 → (행 목록, 읽기 결과 텍스트). 시트나 헤더가 없으면 ValueError."""
    wb = _open(path)
    notes = []
    try:
        cols = _sheet_rows(wb, column_sheet or COLUMN_SHEET, COLUMN_FIELDS, COLUMN_LAST, optional=COLUMN_OPTIONAL)
        tables = _sheet_rows(wb, table_sheet or TABLE_SHEET, TABLE_FIELDS, TABLE_LAST)
        mapping = _sheet_rows(wb, mapping_sheet or MAPPING_SHEET, MAPPING_FIELDS, MAPPING_LAST, notes)
    finally:
        wb.close()
    if not cols:
        raise ValueError(f"'{column_sheet or COLUMN_SHEET}' 시트에 데이터가 없습니다 (2행부터 읽음).")

    subjects, spelling = {}, {}                                     # 테이블(소문자) → 주제영역(대) 목록 / 원래 표기
    for t in tables:
        if t["Table"]:
            k = t["Table"].lower()
            spelling.setdefault(k, t["Table"])
            found = subjects.setdefault(k, [])
            if t["Schema"] and t["Schema"] not in found:
                found.append(t["Schema"])

    ko_names = {}                                                   # 테이블(소문자) → 테이블명(한글). 첫 행에만 적었어도 모든 행에 채움
    for c in cols:
        c[TABLE_KO] = " ".join(c[TABLE_KO].split())
        if c["Table"] and c[TABLE_KO]:
            ko_names.setdefault(c["Table"].lower(), c[TABLE_KO])

    comments, mapped, no_src_table, no_desc = _comments(mapping)
    rows, used, defined, no_mapping = [], {}, set(), []
    for c in cols:
        k = c["Table"].lower()
        if k:
            used.setdefault(k, c["Table"])
        found = subjects.get(k, [])
        row = {"Schema": SUBJECT_SCHEMA.get(found[0], "") if len(found) == 1 else "", "스키마 비고": ""}
        if k not in subjects:
            row["스키마 비고"] = UNMAPPED_SCHEMA
        elif not found:
            row["스키마 비고"] = BLANK_SCHEMA
        elif len(found) > 1:                                        # 둘 이상이면 어느 것인지 알 수 없어 비워 둠
            row["스키마 비고"] = f"스키마명이 여러 개 ({' / '.join(map(_shown, found))})"
        elif not row["Schema"]:
            row["스키마 비고"] = UNKNOWN_SUBJECT
        if not k:
            row["스키마 비고"] = ""
        row.update(c)
        row[TABLE_KO] = c[TABLE_KO] or ko_names.get(k, "")
        ck = (k, c["Column"].lower())
        row["Comment"] = comments.get(ck, "")
        if k and c["Column"]:
            defined.add(ck)
            if ck not in comments:
                no_mapping.append(f"{c['Table']}.{c['Column']}")
        rows.append(row)

    n_cols = sum(1 for c in cols if c["Column"])
    n_none = sum(1 for r in rows if r["Comment"].startswith(NO_SOURCE))
    n_src = sum(1 for r in rows if r["Comment"]) - n_none
    lines = [f"엑셀 읽기 완료: 테이블 {len(used)}개 / 컬럼 {n_cols}개",
             f"COMMENT: 원천테이블.원천칼럼 {n_src}개 / {NO_SOURCE} {n_none}개 / 매핑 없음 {n_cols - n_src - n_none}개"]
    only_mapping = [n for k, n in mapped.items() if k not in defined]
    no_table = [n for k, n in used.items() if k not in subjects]
    no_schema = [n for k, n in used.items() if k in subjects and not subjects[k]]
    many = [f"{n}({' / '.join(map(_shown, subjects[k]))})" for k, n in used.items() if len(subjects.get(k, [])) > 1]
    unknown = [f"{n}({_shown(subjects[k][0])})" for k, n in used.items()
               if len(subjects.get(k, [])) == 1 and subjects[k][0] not in SUBJECT_SCHEMA]
    only_def = [n for k, n in spelling.items() if k not in used]
    if no_table or no_schema or many or unknown:
        lines += ["", "[확인 필요] 스키마를 정할 수 없어 DDL 에서 빠지는 테이블"]
        if no_table:
            lines.append(f"- {UNMAPPED_SCHEMA} (테이블정의 시트에 없는 테이블) {_names(no_table)}")
        if no_schema:
            lines.append(f"- {BLANK_SCHEMA} (주제영역(대)가 빈칸) {_names(no_schema)}")
        if many:
            lines.append(f"- 스키마명이 여러 개 (주제영역(대)가 서로 다름) {_names(many)}")
        if unknown:
            lines.append(f"- {UNKNOWN_SUBJECT} (띄어쓰기까지 같아야 함) {_names(unknown)}")
            lines.append(f"  쓸 수 있는 주제영역: {', '.join(SUBJECT_SCHEMA)}")
    if no_mapping or no_src_table or no_desc:
        lines += ["", "[확인 필요] COMMENT"]
        if no_mapping:
            lines.append(f"- 매핑정의 시트에 없어서 COMMENT 가 비는 컬럼 {_names(no_mapping)}")
        if no_src_table:
            lines.append(f"- 원천칼럼만 있고 원천테이블이 비어 있음 {_names(no_src_table)}")
        if no_desc:
            lines.append(f"- 원천칼럼도 변환 설명도 비어 있음 {_names(no_desc)}")
    no_ko = [n for k, n in used.items() if k not in ko_names]
    if only_def or only_mapping or notes or no_ko:
        lines += ["", "[참고]"] + [f"- {n}" for n in notes]
        if no_ko:
            lines.append(f"- 테이블명(한글)이 없어 테이블 COMMENT 에 PK 만 들어감 {_names(no_ko)}")
        if only_def:
            lines.append(f"- 테이블정의에만 있고 칼럼정의에 컬럼이 없음 {_names(only_def)}")
        if only_mapping:
            lines.append(f"- 매핑정의에만 있고 칼럼정의에 없는 컬럼 {_names(only_mapping)}")
    return rows, "\n".join(lines)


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
