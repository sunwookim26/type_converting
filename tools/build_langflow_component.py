"""Langflow 에 붙여 넣을 단일 파일 생성.

python tools/build_langflow_component.py
→ langflow_component/SourceToIcebergDDL.py  (ddlconv/core.py + 컴포넌트 클래스)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "ddlconv", "core.py")
TEMPLATE = os.path.join(ROOT, "langflow_component", "component_template.py")
OUTPUT = os.path.join(ROOT, "langflow_component", "SourceToIcebergDDL.py")

BEGIN = "# --- BEGIN DEV IMPORT ---"
END = "# --- END DEV IMPORT ---"

HEADER = '''"""원천 → Iceberg DDL (Langflow 커스텀 컴포넌트, 자동 생성 파일)

Langflow 에서 Custom Component 를 추가하고 Code 창에 이 파일 내용을 통째로 붙여 넣으세요.
수정은 ddlconv/core.py, langflow_component/component_template.py 에서 하고
`python tools/build_langflow_component.py` 로 다시 생성합니다.
"""
'''


def build() -> str:
    with open(CORE, encoding="utf-8") as f:
        core = f.read().rstrip() + "\n"
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    # 템플릿 docstring 제거
    if tpl.startswith('"""'):
        tpl = tpl[tpl.index('"""', 3) + 3:].lstrip("\n")
    head, rest = tpl.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return HEADER + head + "\n" + core + "\n" + tail.lstrip("\n")


def main(check: bool = False) -> int:
    text = build()
    if check:
        with open(OUTPUT, encoding="utf-8") as f:
            if f.read() != text:
                print("SourceToIcebergDDL.py 가 최신이 아닙니다. build 를 다시 실행하세요.")
                return 1
        return 0
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    sys.exit(main(check="--check" in sys.argv))
