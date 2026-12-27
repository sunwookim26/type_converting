"""Bronze DDL 제외 목록 정리  (Langflow 커스텀 컴포넌트, 이 파일 그대로 붙여 넣기)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고 Check & Save.
연결  : 02_Bronze_DDL 의 'DDL' → 이 컴포넌트의 'DDL'
        (파일로 저장) 이 컴포넌트의 '제외 목록' → DDL_SaveToSql 의 '저장할 텍스트', 파일 이름은 column_exception.txt
출력  : 제외 목록(텍스트). DDL 주석에서 빠진 컬럼과 테이블을 이유와 함께 뽑는다
"""
import re

from langflow.custom import Component
from langflow.io import MultilineInput, Output
from langflow.schema.message import Message

COLUMN_LINE = re.compile(r"^-- (.+?) : (.+) \(컬럼 제외\)$")      # -- rmk : 속성순번 없음 (컬럼 제외)
REASON_LINE = re.compile(r"^-- (.+?) : (.+)$")                    # -- pur_po : 스키마명 없음
SECTION_LINE = re.compile(r"^-- =====.*=====$")                   # 맨 위의 '만들지 않은 테이블' 제목
CREATE_LINE = re.compile(r"^CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(.+?)\s*\($", re.IGNORECASE)


def _table_name(full: str) -> str:
    """my_catalog."영업".ord_mst → ord_mst"""
    parts = re.findall(r'"(?:[^"]|"")*"|[^."]+', full)
    return parts[-1].strip().strip('"') if parts else full


def parse_exceptions(ddl: str):
    """DDL 텍스트 → ([(테이블, 컬럼, 이유)], [(테이블 또는 엑셀 행, 이유)])"""
    columns, tables, waiting = [], [], []
    in_section = False
    for line in (ln.rstrip() for ln in ddl.splitlines()):
        if SECTION_LINE.match(line):
            in_section = True
            continue
        if in_section:
            m = REASON_LINE.match(line)
            if m:
                tables.append(m.groups())
                continue
            in_section = False                                    # 빈 줄이면 맨 위 목록이 끝난 것
        m = COLUMN_LINE.match(line)
        if m:
            waiting.append(m.groups())                            # 테이블명은 바로 아래 CREATE TABLE 에 있음
            continue
        m = CREATE_LINE.match(line)
        if m:
            name = _table_name(m.group(1))
            columns += [(name, col, why) for col, why in waiting]
            waiting = []
    return columns, tables


def exception_text(ddl: str) -> str:
    columns, tables = parse_exceptions(ddl)
    lines = [f"DDL 제외 목록: 컬럼 {len(columns)}개 / 테이블 {len(tables)}개", "",
             f"[컬럼 제외] {len(columns)}개  (테이블명 - 컬럼명 : 이유)"]
    lines += [f"{t} - {c} : {why}" for t, c, why in columns] or ["없음"]
    lines += ["", f"[테이블 제외] {len(tables)}개  (테이블명 : 이유)"]
    lines += [f"{t} : {why}" for t, why in tables] or ["없음"]
    return "\n".join(lines)


class CheckColumnException(Component):
    display_name = "Bronze DDL 제외 목록"
    description = "Bronze DDL 의 주석에서 빠진 컬럼(테이블명, 컬럼명, 이유)과 만들지 않은 테이블을 뽑아 텍스트로 정리한다."
    icon = "list-x"
    name = "CheckColumnException"

    inputs = [
        MultilineInput(name="ddl", display_name="DDL", input_types=["Message"], value="", required=True,
                       info="02_Bronze_DDL 의 'DDL' 출력을 연결. 저장해 둔 .sql 내용을 직접 붙여 넣어도 됨"),
    ]

    outputs = [
        Output(display_name="제외 목록", name="exceptions", method="build_exceptions"),
    ]

    def build_exceptions(self) -> Message:
        ddl = self.ddl
        if ddl is not None and not isinstance(ddl, str):
            ddl = getattr(ddl, "text", None) or str(ddl)
        if not re.search(r"(?im)^(CREATE\s+TABLE\b|-- =====)", ddl or ""):
            raise ValueError("DDL 이 없습니다. 02_Bronze_DDL 의 'DDL' 출력을 연결하세요.")
        text = exception_text(ddl)
        self.status = text.split("\n", 1)[0]
        return Message(text=text)
