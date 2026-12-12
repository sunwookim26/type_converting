"""Veeva Vault 필드 타입 → 중간 타입.

Vault 메타데이터 API(/metadata/vobjects/...) 의 field type 이름 기준.
Vault 는 RDBMS 가 아니라서 '원천 DDL' 은 참고용으로만 생성된다.
"""
from __future__ import annotations

from .. import model as m
from ..model import Canonical
from ._base import Ctx, decimal, simple, string

NAME = "veeva"
DESCRIPTION = "Veeva Vault 필드 타입(String, Number, Date, DateTime, Picklist ...)"


def _number(ctx: Ctx) -> Canonical:
    if ctx.p is None:
        return Canonical(m.DOUBLE, warnings=["Number 자릿수 정보 없음 → DOUBLE, 필드 설정(max/decimal places) 확인 필요"])
    return decimal()(ctx)


RULES = {
    "STRING": string(),
    "TEXT": string(),
    "LONGTEXT": string(),
    "RICHTEXT": string(),
    "PICKLIST": string(note="Picklist 는 값 이름(name__c) 문자열, 다중 선택이면 콤마 구분"),
    "OBJECT": string(note="Object 참조 → 참조 레코드 ID 문자열"),
    "PARENT_REFERENCE": string(),
    "LOOKUP": string(),
    "ID": string(),
    "ID_STRING": string(),
    "COMPONENT": string(),
    "LINK": string(),
    "FORMULA": string(note="Formula 결과 타입 확인 필요, 임시로 문자열"),
    "NUMBER": _number,
    "CURRENCY": decimal(default_p=38, default_s=6),
    "PERCENT": decimal(default_p=38, default_s=6),
    "BOOLEAN": simple(m.BOOLEAN),
    "YESNO": simple(m.BOOLEAN),
    "DATE": simple(m.DATE),
    "DATETIME": simple(m.TIMESTAMP_TZ, note="Vault DateTime 은 UTC 기준"),
}

ALIASES = {
    "YES/NO": "YESNO",
    "YES_NO": "YESNO",
    "LONG TEXT": "LONGTEXT",
    "RICH TEXT": "RICHTEXT",
    "DATE TIME": "DATETIME",
}
