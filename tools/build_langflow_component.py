"""Langflow 에 붙여 넣을 원천 시스템별 단일 파일 생성.

python tools/build_langflow_component.py          # 생성
python tools/build_langflow_component.py --check  # 최신인지 확인

ddlconv/core.py + langflow_component/raw/component_template.py 를 합치고,
원천 시스템(SOURCE_KEY/LABEL)과 클래스 이름을 채워 langflow_component/raw/DDL_*.py 를 만든다.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "ddlconv", "core.py")
TEMPLATE = os.path.join(ROOT, "langflow_component", "raw", "component_template.py")
CHECKER = os.path.join(ROOT, "ddlconv", "checker.py")
CHECKER_TEMPLATE = os.path.join(ROOT, "langflow_component", "raw", "checker_template.py")
CHECKER_FILE = "DDL_Checker.py"
CHECKER_HEADER = '''"""Iceberg DDL 점검  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣는다.
연결  : 변환 컴포넌트(DDL_*.py)의 'Iceberg DDL' 출력 → 이 컴포넌트의 'Iceberg DDL' 입력
출력  : 점검 결과(텍스트), 점검 표(표), DDL(텍스트, 옵션에 따라 오류 테이블 제외)

수정은 ddlconv/checker.py, langflow_component/raw/checker_template.py 에서 하고
`python tools/build_langflow_component.py` 로 다시 생성한다.
"""
'''
OUT_DIR = os.path.join(ROOT, "langflow_component", "raw")

BEGIN = "# --- BEGIN DEV IMPORT ---"
END = "# --- END DEV IMPORT ---"

# (파일 이름, 매핑 규칙 키, 화면 표시 이름, 클래스 이름 접미어)
SYSTEMS = [
    ("DDL_VeevaVault.py", "veeva", "Veeva Vault", "VeevaVault"),
    ("DDL_Oracle_10_2_0_5.py", "oracle", "Oracle 10.2.0.5", "Oracle10205"),
    ("DDL_Oracle_11_2_0_4.py", "oracle", "Oracle 11.2.0.4", "Oracle11204"),
    ("DDL_Oracle_12_2_0_1.py", "oracle", "Oracle 12.2.0.1", "Oracle12201"),
    ("DDL_MSSQL_2012.py", "mssql", "MS-SQL 2012", "MSSQL2012"),
    ("DDL_MSSQL_2017.py", "mssql", "MS-SQL 2017", "MSSQL2017"),
    ("DDL_MSSQL_2019.py", "mssql", "MS-SQL 2019", "MSSQL2019"),
    ("DDL_IBM_DB2.py", "db2", "IBM DB2", "IBMDB2"),
    ("DDL_MySQL_8_4.py", "mysql", "MySQL 8.4", "MySQL84"),
    ("DDL_SAP_ABAP.py", "sap_abap", "SAP (ABAP 타입)", "SAPABAP"),
    ("DDL_Maximo.py", "maximo", "IBM Maximo", "Maximo"),
    ("DDL_Salesforce.py", "salesforce", "Salesforce", "Salesforce"),
]

HEADER = '''"""Iceberg DDL 생성기 · {label}  (Langflow 커스텀 컴포넌트, 자동 생성 파일)

사용법: Langflow 에서 Custom Component 를 추가하고 Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣는다.
입력  : 엑셀 파싱 결과 (헤더: Schema, Table, Column, Data Type, Max Length, Precision, Scale, PK(Y/N), Nullable(Y/N))
출력  : 원천 DDL(텍스트), Iceberg DDL(텍스트), 매핑 리포트(표)

수정은 ddlconv/core.py, langflow_component/raw/component_template.py 에서 하고
`python tools/build_langflow_component.py` 로 다시 생성한다.
"""
'''


def build(source_key, label, suffix) -> str:
    with open(CORE, encoding="utf-8") as f:
        core = f.read().rstrip() + "\n"
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    if tpl.startswith('"""'):                      # 템플릿 docstring 제거
        tpl = tpl[tpl.index('"""', 3) + 3:].lstrip("\n")
    head, rest = tpl.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    tail = (tail.replace("__SOURCE_KEY__", source_key)
                .replace("__SOURCE_LABEL__", label)
                .replace("__SUFFIX__", suffix))
    return HEADER.format(label=label) + head + "\n" + core + "\n" + tail.lstrip("\n")


def build_checker() -> str:
    """점검 컴포넌트: 변환기와 같은 예약어/공통 적재 컬럼을 쓰도록 core 의 값을 넣어 준다."""
    sys.path.insert(0, ROOT)
    from ddlconv import core
    consts = ("# 변환기(ddlconv/core.py)와 같은 값 — 생성 시 자동으로 넣음\n"
              f"PRESTO_RESERVED = {{{', '.join(repr(w) for w in sorted(core.PRESTO_RESERVED))}}}\n"
              f"AUDIT_COLUMNS = {core.AUDIT_COLUMNS!r}\n")
    with open(CHECKER, encoding="utf-8") as f:
        checker = f.read().rstrip() + "\n"
    with open(CHECKER_TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    tpl = tpl[tpl.index('"""', 3) + 3:].lstrip("\n")
    head, rest = tpl.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return CHECKER_HEADER + head + "\n" + consts + "\n" + checker + "\n" + tail.lstrip("\n")


def main(check: bool = False) -> int:
    stale = []
    targets = [(fname, lambda k=key, l=label, s=suffix: build(k, l, s)) for fname, key, label, suffix in SYSTEMS]
    targets.append((CHECKER_FILE, build_checker))
    for fname, make in targets:
        path = os.path.join(OUT_DIR, fname)
        text = make()
        if check:
            cur = open(path, encoding="utf-8").read() if os.path.exists(path) else None
            if cur != text:
                stale.append(fname)
            continue
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(path)
    if stale:
        print("최신이 아닌 파일:", ", ".join(stale), "→ build 를 다시 실행하세요.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(check="--check" in sys.argv))
