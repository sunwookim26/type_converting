"""원천별 매핑에서 같이 쓰는 도구.

새 원천을 추가할 때는 다른 파일(mssql.py 등)을 복사해서
RULES 딕셔너리만 고치면 된다.

RULES 형식:
    "원천 타입 이름(대문자, 괄호 제외)": 규칙 함수(ctx) -> Canonical
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional

from .. import model as m
from ..model import Canonical, Column
from ..typeparse import parse_type


@dataclass
class Ctx:
    base: str
    raw: str
    p: Optional[int]       # precision 또는 길이
    s: Optional[int]       # scale
    is_max: bool


Rule = Callable[[Ctx], Canonical]


def make_ctx(col: Column) -> Ctx:
    pt = parse_type(col.source_type)
    if pt.args:
        p = pt.arg(0)
        s = pt.arg(1)
    else:
        p, s = col.precision, col.scale
    is_max = pt.is_max or col.is_max or (p is not None and p < 0)
    if is_max:
        p = None
    return Ctx(base=pt.base, raw=pt.raw, p=p, s=s, is_max=is_max)


def frac_digits(ctx: Ctx) -> Optional[int]:
    """날짜/시간 타입의 소수초 자릿수.

    메타 추출 방식에 따라 엑셀 값이 다르다.
      - INFORMATION_SCHEMA.DATETIME_PRECISION, 타입 문자열 datetime2(7): precision=7
      - SQL Server sys.columns: datetime2(7) → precision=27, scale=7
    precision 이 9 를 넘으면 전체 자릿수로 보고 scale 을 소수초로 쓴다.
    """
    if ctx.p is not None and ctx.p > 9:
        return ctx.s
    return ctx.p


def convert(col: Column, rules: Dict[str, Rule], aliases: Dict[str, str], source: str) -> Canonical:
    ctx = make_ctx(col)
    key = aliases.get(ctx.base, ctx.base)
    rule = rules.get(key)
    if rule is None:
        c = Canonical(m.STRING)
        c.warnings.append(f"[{source}] 매핑 없는 타입 '{col.source_type}' → STRING 으로 임시 처리")
        return c
    return rule(ctx)


# ---- 자주 쓰는 규칙 생성기 -------------------------------------------------

def simple(kind: str, note: Optional[str] = None) -> Rule:
    def _r(ctx: Ctx) -> Canonical:
        c = Canonical(kind)
        if note:
            c.warnings.append(note)
        return c
    return _r


def string(fixed: bool = False, note: Optional[str] = None) -> Rule:
    def _r(ctx: Ctx) -> Canonical:
        c = Canonical(m.STRING, length=ctx.p, fixed=fixed)
        if note:
            c.warnings.append(note)
        return c
    return _r


def binary(note: Optional[str] = None) -> Rule:
    def _r(ctx: Ctx) -> Canonical:
        c = Canonical(m.BINARY, length=ctx.p)
        if note:
            c.warnings.append(note)
        return c
    return _r


def decimal(default_p: Optional[int] = None, default_s: Optional[int] = None,
            fixed_p: Optional[int] = None, fixed_s: Optional[int] = None) -> Rule:
    """DECIMAL(p,s). 원천에 p가 없으면 default 사용(없으면 경고 후 38,10)."""
    def _r(ctx: Ctx) -> Canonical:
        c = Canonical(m.DECIMAL)
        p = fixed_p if fixed_p is not None else ctx.p
        s = fixed_s if fixed_s is not None else ctx.s
        if p is None:
            if default_p is not None:
                p = default_p
                s = default_s if s is None else s
            else:
                p, s = 38, 10 if s is None else s
                c.warnings.append(f"precision 없음('{ctx.raw}') → DECIMAL(38,{s}) 로 가정, 원천 확인 필요")
        if s is None:
            s = 0
        if s < 0:
            c.warnings.append(f"음수 scale({s}) → scale 0 으로 변환, 값 범위 확인 필요")
            p, s = p - s, 0
        if p > m.MAX_DECIMAL_PRECISION:
            c.warnings.append(f"precision {p} > 38 → 38 로 축소, 값 손실 가능")
            s = max(0, s - (p - m.MAX_DECIMAL_PRECISION))
            p = m.MAX_DECIMAL_PRECISION
        if s > p:
            c.warnings.append(f"scale({s}) > precision({p}) → precision 을 {s} 로 맞춤")
            p = min(s, m.MAX_DECIMAL_PRECISION)
            s = min(s, p)
        c.precision, c.scale = p, s
        return c
    return _r


def float_by_bits(single_max_bits: int = 24) -> Rule:
    """FLOAT(n): n<=24 이면 REAL, 그 이상(또는 미지정)이면 DOUBLE."""
    def _r(ctx: Ctx) -> Canonical:
        if ctx.p is not None and ctx.p <= single_max_bits:
            return Canonical(m.REAL)
        return Canonical(m.DOUBLE)
    return _r
