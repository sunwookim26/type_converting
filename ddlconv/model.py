"""공통 데이터 모델.

원천 타입은 먼저 '중간(canonical) 타입'으로 바뀐 뒤, 타겟(Presto/Spark Iceberg)별로 렌더링된다.
원천이 늘어나면 mappings/ 에 파일 하나만 추가하면 되고, 타겟이 늘어나면 targets/ 에 하나만 추가하면 된다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# 중간 타입 종류
BOOLEAN = "BOOLEAN"
TINYINT = "TINYINT"      # -128~127 (부호 있는 1바이트)
SMALLINT = "SMALLINT"
INT = "INT"
BIGINT = "BIGINT"
DECIMAL = "DECIMAL"
REAL = "REAL"            # 4바이트 부동소수
DOUBLE = "DOUBLE"
STRING = "STRING"
BINARY = "BINARY"
DATE = "DATE"
TIME = "TIME"
TIMESTAMP = "TIMESTAMP"          # 타임존 없음
TIMESTAMP_TZ = "TIMESTAMP_TZ"    # 타임존 있음
UUID = "UUID"
UNKNOWN = "UNKNOWN"

MAX_DECIMAL_PRECISION = 38


@dataclass
class Canonical:
    kind: str
    length: Optional[int] = None      # 문자/바이너리 길이 (참고용, Iceberg는 길이 제약 없음)
    precision: Optional[int] = None   # DECIMAL 전체 자릿수
    scale: Optional[int] = None       # DECIMAL 소수 자릿수
    fixed: bool = False               # CHAR 처럼 고정 길이였는지
    warnings: List[str] = field(default_factory=list)


@dataclass
class Column:
    name: str
    source_type: str                  # 엑셀에 적힌 타입 원문
    precision: Optional[int] = None   # 엑셀 precision 컬럼 (문자형이면 길이로 해석)
    scale: Optional[int] = None
    is_pk: bool = False
    is_max: bool = False              # varchar(max) 등
    nullable: Optional[bool] = None
    comment: Optional[str] = None
    row_no: Optional[int] = None      # 엑셀 행 번호 (리포트용)


@dataclass
class Table:
    name: str
    schema: Optional[str] = None
    columns: List[Column] = field(default_factory=list)

    @property
    def pk_columns(self) -> List[Column]:
        return [c for c in self.columns if c.is_pk]
