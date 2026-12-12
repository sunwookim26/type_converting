"""Azure Data Factory 중간(interim) 타입 → 중간 타입.

ADF 복사 작업 매핑에 나오는 .NET 계열 타입(Int32, String, DateTime ...) 용.
메타데이터가 SQL Server 타입 이름(int, nvarchar ...)으로 되어 있으면 --source mssql 을 쓰면 된다.
ADF 타입만 보고는 원천의 정확한 정밀도/길이를 알 수 없으므로 경고를 남긴다.
"""
from __future__ import annotations

from .. import model as m
from ._base import binary, decimal, simple, string

NAME = "adf"
DESCRIPTION = "Azure Data Factory interim 타입(Int32, String, DateTime 등)"

RULES = {
    "BOOLEAN": simple(m.BOOLEAN),
    "BYTE": simple(m.SMALLINT),       # 0~255
    "SBYTE": simple(m.TINYINT),
    "INT16": simple(m.SMALLINT),
    "UINT16": simple(m.INT),
    "INT32": simple(m.INT),
    "UINT32": simple(m.BIGINT),
    "INT64": simple(m.BIGINT),
    "UINT64": decimal(fixed_p=20, fixed_s=0),
    "SINGLE": simple(m.REAL),
    "DOUBLE": simple(m.DOUBLE),
    "DECIMAL": decimal(),
    "STRING": string(),
    "CHAR[]": string(),
    "GUID": string(),
    "BYTE[]": binary(),
    "DATE": simple(m.DATE),
    "DATETIME": simple(m.TIMESTAMP),
    "DATETIMEOFFSET": simple(m.TIMESTAMP_TZ),
    "TIMESPAN": string(note="TimeSpan → 원천이 time 인지 interval 인지 확인 필요, 임시로 문자열"),
}

ALIASES = {
    "BOOL": "BOOLEAN",
    "SYSTEM.STRING": "STRING",
    "SYSTEM.INT32": "INT32",
    "SYSTEM.INT64": "INT64",
    "SYSTEM.DECIMAL": "DECIMAL",
    "SYSTEM.DATETIME": "DATETIME",
    "SYSTEM.BOOLEAN": "BOOLEAN",
    "SYSTEM.DOUBLE": "DOUBLE",
    "SYSTEM.GUID": "GUID",
}
