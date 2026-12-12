"""타입 문자열 파싱.

예)
  "NUMBER(10,2)"                 -> base="NUMBER", args=[10, 2]
  "VARCHAR2(100 BYTE)"           -> base="VARCHAR2", args=[100]
  "TIMESTAMP(6) WITH TIME ZONE"  -> base="TIMESTAMP WITH TIME ZONE", args=[6]
  "nvarchar(max)"                -> base="NVARCHAR", args=[], is_max=True
  "int unsigned"                 -> base="INT UNSIGNED"
  "CHAR(10) FOR BIT DATA"        -> base="CHAR FOR BIT DATA", args=[10]
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

_PAREN = re.compile(r"\(([^()]*)\)")
_INT = re.compile(r"-?\d+")


@dataclass
class ParsedType:
    base: str
    args: List[int] = field(default_factory=list)
    is_max: bool = False
    raw: str = ""

    def arg(self, i: int) -> Optional[int]:
        return self.args[i] if len(self.args) > i else None


def parse_type(raw: str) -> ParsedType:
    text = (raw or "").strip()
    upper = text.upper()
    groups = _PAREN.findall(upper)
    args: List[int] = []
    is_max = False
    if groups:
        first = groups[0]
        if "MAX" in first:
            is_max = True
        # "*,2" (Oracle NUMBER(*,2)) 는 precision 없음으로 본다
        for part in first.split(","):
            part = part.strip()
            if part == "*":
                args.append(None)  # type: ignore[arg-type]
                continue
            m = _INT.search(part)
            if m:
                args.append(int(m.group()))
    base = _PAREN.sub(" ", upper)
    base = re.sub(r"\s+", " ", base).strip()
    return ParsedType(base=base, args=args, is_max=is_max, raw=text)


def to_int(value) -> Optional[int]:
    """엑셀 셀 값을 정수로. 빈 값/숫자 아님은 None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int,)):
        return value
    if isinstance(value, float):
        return int(value)
    s = str(value).strip()
    if not s:
        return None
    m = _INT.fullmatch(s.replace(",", "")) or _INT.fullmatch(s.split(".")[0])
    return int(m.group()) if m else None
