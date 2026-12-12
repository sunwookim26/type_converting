from __future__ import annotations

import re
from typing import Iterable, Optional

_SIMPLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def quote_ident(name: str, open_q: str = '"', close_q: Optional[str] = None,
                reserved: Iterable[str] = (), force: bool = False) -> str:
    close_q = close_q or open_q
    if not force and _SIMPLE.match(name) and name.upper() not in reserved:
        return name
    escaped = name.replace(close_q, close_q * 2)
    return f"{open_q}{escaped}{close_q}"


def sql_str(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def has_special(name: str) -> bool:
    return not _SIMPLE.match(name)


def sanitize(name: str) -> str:
    """영문/숫자/_ 외 문자는 _ 로 바꾼다. (예: SAP '/BIC/AZTEST' → '_bic_aztest')"""
    s = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if s and s[0].isdigit():
        s = "_" + s
    return s
