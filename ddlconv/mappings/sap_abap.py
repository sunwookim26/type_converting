"""SAP ABAP Dictionary(DDIC) 데이터 타입 → 중간 타입.

SE11 등에서 보이는 DATS, NUMC, CURR 같은 타입 기준.
landing zone 은 '원천 그대로' 가 목적이므로 DATS/TIMS/NUMC 는 문자열로 둔다.
(DATS 에는 '00000000' 같은 유효하지 않은 날짜가 흔해서 DATE 로 바꾸면 적재가 실패할 수 있음)
"""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, binary, decimal, simple, string

NAME = "sap_abap"
DESCRIPTION = "SAP ABAP Dictionary 타입(CHAR, NUMC, DATS, CURR ...)"


def _fixed_len(n: int) -> "callable":
    def _r(ctx: Ctx) -> Canonical:
        return Canonical(m.STRING, length=ctx.p or n, fixed=True)
    return _r


def _decfloat(ctx: Ctx) -> Canonical:
    return Canonical(m.DOUBLE, warnings=["DF16/DF34 (decfloat) → DOUBLE, 정밀도 손실 가능"])


RULES = {
    "CHAR": string(fixed=True),
    "NUMC": string(fixed=True, note="NUMC 는 앞자리 0 을 보존해야 하므로 문자열"),
    "DATS": _fixed_len(8),
    "TIMS": _fixed_len(6),
    "ACCP": _fixed_len(6),
    "CLNT": _fixed_len(3),
    "LANG": _fixed_len(1),
    "CUKY": _fixed_len(5),
    "UNIT": string(fixed=True),
    "SSTRING": string(),
    "STRING": string(),
    "LCHR": string(),
    "DEC": decimal(),
    "CURR": decimal(),
    "QUAN": decimal(),
    "INT1": simple(m.SMALLINT),     # 0~255
    "INT2": simple(m.SMALLINT),
    "INT4": simple(m.INT),
    "INT8": simple(m.BIGINT),
    "PREC": simple(m.SMALLINT),
    "FLTP": simple(m.DOUBLE),
    "D16D": _decfloat,
    "D34D": _decfloat,
    "DF16_DEC": _decfloat,
    "DF34_DEC": _decfloat,
    "DF16_RAW": _decfloat,
    "DF34_RAW": _decfloat,
    "DATN": simple(m.DATE),
    "TIMN": simple(m.TIME),
    "UTCL": simple(m.TIMESTAMP),
    "RAW": binary(),
    "LRAW": binary(),
    "RAWSTRING": binary(),
    "GEOM_EWKB": binary(),
}

ALIASES = {
    "C": "CHAR",
    "N": "NUMC",
    "D": "DATS",
    "T": "TIMS",
    "P": "DEC",
    "I": "INT4",
    "F": "FLTP",
    "X": "RAW",
}
