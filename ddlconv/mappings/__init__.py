"""원천 타입 매핑 레지스트리.

새 원천 추가 방법:
  1) 이 폴더의 파일 하나를 복사해 NAME / DESCRIPTION / RULES / ALIASES 수정
  2) 아래 _MODULES 에 추가
"""
from __future__ import annotations

from typing import Dict

from ..model import Canonical, Column
from . import adf, db2, mssql, mysql, oracle, sap_abap, veeva
from ._base import convert

_MODULES = [mssql, adf, oracle, db2, mysql, sap_abap, veeva]
SOURCES: Dict[str, object] = {mod.NAME: mod for mod in _MODULES}

# 별칭 (CLI 에서 --source sqlserver 처럼 써도 되게)
SOURCE_ALIASES = {
    "sqlserver": "mssql",
    "sql_server": "mssql",
    "ms-sql": "mssql",
    "ora": "oracle",
    "ibm_db2": "db2",
    "db2luw": "db2",
    "mariadb": "mysql",
    "sap": "sap_abap",
    "abap": "sap_abap",
    "veeva_vault": "veeva",
    "vault": "veeva",
}


def resolve_source(name: str) -> str:
    key = (name or "").strip().lower()
    key = SOURCE_ALIASES.get(key, key)
    if key not in SOURCES:
        raise ValueError(f"지원하지 않는 원천 '{name}'. 가능: {', '.join(SOURCES)}")
    return key


def to_canonical(col: Column, source: str) -> Canonical:
    mod = SOURCES[resolve_source(source)]
    return convert(col, mod.RULES, mod.ALIASES, mod.NAME)
