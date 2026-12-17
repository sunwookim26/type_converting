"""시스템별 타입 변환표(TYPE_MAPPING.md) 생성: python tools/gen_type_mapping.py   (확인만: --check)

변환 규칙(ddlconv/core.py)을 실제로 돌려서 표를 만든다. 규칙을 고치면 다시 실행.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from ddlconv.core import SOURCES, Options, convert_rows  # noqa: E402
from build_langflow_component import SYSTEMS  # noqa: E402

OUT = os.path.join(ROOT, "TYPE_MAPPING.md")
FILE_TO_RULE = {f: key for f, key, _, _ in SYSTEMS}
RULE_ORDER = ["mssql", "oracle", "sap_abap", "maximo", "salesforce", "db2", "mysql", "veeva"]
RULE_TITLE = {
    "mssql": "MS-SQL (2012 / 2017 / 2019 공통)",
    "oracle": "Oracle (10.2.0.5 / 11.2.0.4 / 12.2.0.1 공통)",
    "sap_abap": "SAP ABAP 딕셔너리 타입",
    "maximo": "IBM Maximo 속성 타입",
    "salesforce": "Salesforce 필드 타입",
    "db2": "IBM Db2 (대체용: EAM 엑셀이 Db2 타입일 때)",
    "mysql": "MySQL 8.4 (대체용: LAS 엑셀이 MySQL 타입일 때)",
    "veeva": "Veeva Vault 필드 타입 (대체용: EQUIS 엑셀이 Vault 필드 타입일 때)",
}
RULE_FILES = {}
for f, key, _, _ in SYSTEMS:
    RULE_FILES.setdefault(key, []).append(f)


def systems_table():
    """SOURCE_SYSTEMS.md 의 시스템 표를 읽어 '시스템 → 파일 → 규칙' 표로."""
    path = os.path.join(ROOT, "SOURCE_SYSTEMS.md")
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 5 and cells[0].isdigit():
                files = re.findall(r"`(DDL_[A-Za-z0-9_]+\.py)`", cells[4])
                rows.append((cells[1], cells[2], cells[3], files))
    lines = ["| 시스템 | 원천 DB | 솔루션 | 파일 | 변환 규칙 |", "|---|---|---|---|---|"]
    for name, db, sol, files in rows:
        rules = []
        for fl in files:
            r = FILE_TO_RULE.get(fl)
            if r and r not in rules:
                rules.append(r)
        lines.append(f"| {name} | {db} | {sol} | {' / '.join(f'`{x}`' for x in files)} | "
                     f"{', '.join(f'[{RULE_TITLE[r]}](#{anchor(r)})' for r in rules)} |")
    return "\n".join(lines)


def anchor(rule):
    return "rule-" + rule.replace("_", "-")


def convert_one(rule, type_name, length=None, precision=None, scale=None):
    row = {"Table": "T", "Column": "C", "Data Type": type_name, "Max Length": length,
           "Precision": precision, "Scale": scale}
    res = convert_rows([row], rule, Options(audit_columns=False, comment_source_type=False))
    rep = [r for r in res.report if r["컬럼명"] == "C"][0]
    return rep["타겟타입"], (rep["확인사항"] or "").replace("|", "/")


def _needs_digits(target, note):
    return target.startswith("decimal") or "precision" in note.lower() or "자릿수" in note


def rule_table(rule):
    _, rules, aliases, _ = SOURCES[rule]
    alias_of = {}
    for a, t in aliases.items():
        alias_of.setdefault(t, []).append(a)
    lines = ["| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |", "|---|---|---|---|"]
    for t in rules:
        target, note = convert_one(rule, t)
        with_digits = ""
        if _needs_digits(target, note):
            t2, _ = convert_one(rule, t, length=18, precision=18, scale=2)
            with_digits = f"`{t2}`" if t2 != target else "같음"
        name = f"`{t}`"
        if alias_of.get(t):
            name += " <br>(= " + ", ".join(f"`{a}`" for a in sorted(alias_of[t])) + ")"
        lines.append(f"| {name} | `{target}` | {with_digits} | {note} |")
    return "\n".join(lines)


def build():
    parts = [
        "# 시스템별 타입 변환표",
        "",
        "> 이 문서는 `python tools/gen_type_mapping.py` 로 **변환 코드를 실제로 돌려서** 만든 표입니다. 손으로 고치지 마세요.",
        "> 테이블 이름 규칙: `raw_iceberg.{원천 시스템 소문자}.{테이블명 소문자}` (예: BSCM → `raw_iceberg.bscm.table_temp`)",
        "",
        "## 읽는 법",
        "",
        "- **원천 타입**: 엑셀 `Data Type` 칸 값 (대소문자 무시). 괄호 안 별칭도 같은 타입으로 봅니다.",
        "- **Presto (Iceberg)**: 만들어지는 DDL 타입. Iceberg 에 저장될 때는 `varchar`→`string`, `integer`→`int`, "
        "`bigint`→`long`, `real`→`float` 처럼 Iceberg 이름으로 바뀝니다 (같은 타입).",
        "- **자릿수 있을 때**: 엑셀 Max Length / Precision / Scale 칸에 18, 2 를 넣었을 때 결과 (숫자형만).",
        "- `varchar` 는 Iceberg 문자열에 길이가 없어서 원천 길이와 관계없이 `varchar` 입니다 (원천 타입·길이는 컬럼 COMMENT 에 남음).",
        "- 표에 없는 타입은 `varchar` 로 임시 처리하고 매핑 리포트 `확인사항` 에 \"매핑 없는 타입\" 으로 표시합니다.",
        "- 옵션: `time` → (고급) TIME 처리, `timestamp with time zone` → (고급) 타임존 timestamp 처리 로 바꿀 수 있습니다. 아래 표는 기본값 기준.",
        "",
        "## 시스템 → 파일 → 변환 규칙",
        "",
        systems_table(),
        "",
        "엑셀 Data Type 이 위와 다른 계열로 적혀 있으면(예: MDM 이 Oracle 타입) 대체 파일을 씁니다 → "
        "[`SOURCE_SYSTEMS.md`](SOURCE_SYSTEMS.md) 비고 참고.",
        "",
    ]
    for rule in RULE_ORDER:
        files = ", ".join(f"`{f}`" for f in RULE_FILES.get(rule, []))
        parts += [f'<a id="{anchor(rule)}"></a>', "", f"## {RULE_TITLE[rule]}", "", f"파일: {files}", "",
                  rule_table(rule), ""]
    return "\n".join(parts).rstrip() + "\n"


def main(check=False):
    text = build()
    if check:
        cur = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
        print("OK" if cur == text else "다시 생성 필요: TYPE_MAPPING.md")
        return 0 if cur == text else 1
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
