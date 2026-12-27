"""Bronze Langflow 컴포넌트(단일 파일) 생성
python tools/build_bronze_component.py          # 생성
python tools/build_bronze_component.py --check  # 최신인지 확인

bronzeddl/core.py + langflow_component/bronze/common_template.py 를 각 템플릿의 DEV IMPORT 자리에 넣어
langflow_component/bronze/Bronze_Validator.py, 02_Bronze_DDL.py 를 만든다.
01_Bronze_ExcelReader.py 는 bronzeddl/excel.py + excel_template.py 로 만든다.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LF = os.path.join(ROOT, "langflow_component", "bronze")
BEGIN, END = "# --- BEGIN DEV IMPORT ---", "# --- END DEV IMPORT ---"

TARGETS = [
    ("Bronze_Validator.py", "validator_template.py", "Bronze 데이터타입 검증",
     "'Bronze 설계 엑셀 읽기' 의 설계 데이터 → 이 컴포넌트의 '설계 엑셀'\n출력  : 검증 결과(텍스트), 문제 목록(표), 정리된 데이터(표)"),
    ("02_Bronze_DDL.py", "ddl_template.py", "Bronze Iceberg DDL",
     "'Bronze 설계 엑셀 읽기' 의 설계 데이터 → 이 컴포넌트의 '설계 데이터' → DDL 출력을 'DDL 파일 저장'(DDL_SaveToSql.py)의 '저장할 텍스트'로\n"
     "출력  : DDL(텍스트), 생성 결과(표)"),
    ("01_Bronze_ExcelReader.py", "excel_template.py", "Bronze 설계 엑셀 읽기",
     "이 컴포넌트에 엑셀을 올림 → 설계 데이터 출력을 'Bronze 데이터타입 검증', 'Bronze Iceberg DDL' 에 연결\n"
     "출력  : 설계 데이터(표), 읽기 결과(텍스트)"),
]
READER = "01_Bronze_ExcelReader.py"            # core/common 대신 excel.py 만 넣는다


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def build(out, template, title, wiring):
    tpl = read(os.path.join(LF, template))
    tpl = tpl[tpl.index('"""', 3) + 3:].lstrip("\n")          # 개발용 docstring 제거
    head, rest = tpl.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    src = "excel.py" if out == READER else "core.py"
    core = read(os.path.join(ROOT, "bronzeddl", src)).rstrip() + "\n"
    common = "" if out == READER else read(os.path.join(LF, "common_template.py")).rstrip() + "\n\n\n"
    header = (f'"""{title}  (Langflow 커스텀 컴포넌트, 자동 생성 파일)\n\n'
              "사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고\n"
              "        Check & Save.\n"
              f"연결  : {wiring}\n\n"
              f"수정은 bronzeddl/{src}, langflow_component/bronze/*_template.py 에서 하고\n"
              "`python tools/build_bronze_component.py` 로 다시 생성.\n"
              '"""\n')
    return header + head + "\n" + core + "\n\n" + common + tail.lstrip("\n")


def main(check=False):
    stale = []
    for out, template, title, wiring in TARGETS:
        path = os.path.join(LF, out)
        txt = build(out, template, title, wiring)
        compile(txt, out, "exec")
        if check:
            if not os.path.exists(path) or read(path) != txt:
                stale.append(out)
        else:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt)
            print(path)
    if check:
        print("OK" if not stale else "다시 생성 필요: " + ", ".join(stale))
        return 1 if stale else 0
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
