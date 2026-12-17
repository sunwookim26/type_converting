# 시스템별 타입 변환표

> 이 문서는 `python tools/gen_type_mapping.py` 로 **변환 코드를 실제로 돌려서** 만든 표입니다. 손으로 고치지 마세요.
> 테이블 이름 규칙: `raw_iceberg.{원천 시스템 소문자}.{테이블명 소문자}` (예: BSCM → `raw_iceberg.bscm.table_temp`)

## 읽는 법

- **원천 타입**: 엑셀 `Data Type` 칸 값 (대소문자 무시). 괄호 안 별칭도 같은 타입으로 봅니다.
- **Presto (Iceberg)**: 만들어지는 DDL 타입. Iceberg 에 저장될 때는 `varchar`→`string`, `integer`→`int`, `bigint`→`long`, `real`→`float` 처럼 Iceberg 이름으로 바뀝니다 (같은 타입).
- **자릿수 있을 때**: 엑셀 Max Length / Precision / Scale 칸에 18, 2 를 넣었을 때 결과 (숫자형만).
- `varchar` 는 Iceberg 문자열에 길이가 없어서 원천 길이와 관계없이 `varchar` 입니다 (원천 타입·길이는 컬럼 COMMENT 에 남음).
- 표에 없는 타입은 `varchar` 로 임시 처리하고 매핑 리포트 `확인사항` 에 "매핑 없는 타입" 으로 표시합니다.
- 옵션: `time` → (고급) TIME 처리, `timestamp with time zone` → (고급) 타임존 timestamp 처리 로 바꿀 수 있습니다. 아래 표는 기본값 기준.

## 시스템 → 파일 → 변환 규칙

| 시스템 | 원천 DB | 솔루션 | 파일 | 변환 규칙 |
|---|---|---|---|---|
| EQUIS | Veeva Vault | Veeva | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| MDM | Oracle 11.2.0.4 | SAP MDG 7.0 SP05 | `DDL_SAP_ABAP.py` | [SAP ABAP 딕셔너리 타입](#rule-sap-abap) |
| LIMS 1.0 / LIMS 2.0 | MS-SQL 2017 | STARLIMS | `DDL_MSSQL_2017.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| ERP | Oracle 10.2.0.5 | SAP ERP ECC 6.0 EhP4 | `DDL_Oracle_10_2_0_5.py` | [Oracle (10.2.0.5 / 11.2.0.4 / 12.2.0.1 공통)](#rule-oracle) |
| EAM | IBM DB2 11.1.0.0 | IBM Maximo | `DDL_Maximo.py` | [IBM Maximo 속성 타입](#rule-maximo) |
| MES | MS-SQL 2012, 2019 | Syncade | `DDL_MSSQL_2012.py` / `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| MX | MS-SQL 2019 Enterprise | Manufacturing Excellence | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| SHE | Oracle 11.2.0.4 | Nexacro | `DDL_Oracle_11_2_0_4.py` | [Oracle (10.2.0.5 / 11.2.0.4 / 12.2.0.1 공통)](#rule-oracle) |
| SCP | MS-SQL 2019 Standard | In house | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| CAMS | MS-SQL 2019 | IdentityIQ | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| SRM | Oracle 12.2.0.1.0 | emro SMARTsuite 9.1 | `DDL_Oracle_12_2_0_1.py` | [Oracle (10.2.0.5 / 11.2.0.4 / 12.2.0.1 공통)](#rule-oracle) |
| BCMS | MS-SQL 2019 | (없음) | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| SFDC | Salesforce | Salesforce | `DDL_Salesforce.py` | [Salesforce 필드 타입](#rule-salesforce) |
| BSCM | MS-SQL 2017 | AUD Platform | `DDL_MSSQL_2017.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| CRMS | MS-SQL 2019 | (없음) | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |
| LAS | MySQL 8.4 | Law.ai | `DDL_MSSQL_2019.py` | [MS-SQL (2012 / 2017 / 2019 공통)](#rule-mssql) |

엑셀 Data Type 이 위와 다른 계열로 적혀 있으면(예: MDM 이 Oracle 타입) 대체 파일을 씁니다 → [`SOURCE_SYSTEMS.md`](SOURCE_SYSTEMS.md) 비고 참고.

<a id="rule-mssql"></a>

## MS-SQL (2012 / 2017 / 2019 공통)

파일: `DDL_MSSQL_2012.py`, `DDL_MSSQL_2017.py`, `DDL_MSSQL_2019.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `BIT` | `boolean` |  |  |
| `TINYINT` | `integer` |  |  |
| `SMALLINT` | `integer` |  |  |
| `INT` <br>(= `INTEGER`) | `integer` |  |  |
| `BIGINT` | `bigint` |  |  |
| `DECIMAL` <br>(= `DEC`) | `decimal(18,0)` | `decimal(18,2)` |  |
| `NUMERIC` | `decimal(18,0)` | `decimal(18,2)` |  |
| `MONEY` | `decimal(19,4)` | 같음 |  |
| `SMALLMONEY` | `decimal(10,4)` | 같음 |  |
| `FLOAT` <br>(= `DOUBLE PRECISION`) | `double` |  |  |
| `REAL` | `real` |  |  |
| `DATE` | `date` |  |  |
| `TIME` | `time` |  | Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `DATETIME` | `timestamp` |  |  |
| `DATETIME2` | `timestamp` |  |  |
| `SMALLDATETIME` | `timestamp` |  |  |
| `DATETIMEOFFSET` | `timestamp with time zone` |  | Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp) |
| `CHAR` <br>(= `CHARACTER`) | `varchar` |  |  |
| `NCHAR` <br>(= `NATIONAL CHAR`, `NATIONAL CHARACTER`) | `varchar` |  |  |
| `VARCHAR` <br>(= `CHARACTER VARYING`) | `varchar` |  |  |
| `NVARCHAR` <br>(= `NATIONAL CHAR VARYING`, `NATIONAL CHARACTER VARYING`) | `varchar` |  |  |
| `TEXT` | `varchar` |  |  |
| `NTEXT` | `varchar` |  |  |
| `SYSNAME` | `varchar` |  |  |
| `XML` | `varchar` |  | XML → 문자열로 적재 |
| `UNIQUEIDENTIFIER` | `varchar` |  |  |
| `BINARY` | `varbinary` |  |  |
| `VARBINARY` <br>(= `BINARY VARYING`) | `varbinary` |  |  |
| `IMAGE` | `varbinary` |  |  |
| `ROWVERSION` | `varbinary` |  | rowversion 은 날짜가 아닌 8바이트 버전 값 → BINARY |
| `TIMESTAMP` | `varbinary` |  | SQL Server timestamp 는 rowversion(8바이트 버전 값) → BINARY |
| `SQL_VARIANT` | `varchar` |  | sql_variant → 문자열로 적재, 원천 값 형태 확인 필요 |
| `HIERARCHYID` | `varbinary` |  | hierarchyid → BINARY, 필요 시 ToString() 으로 추출 검토 |
| `GEOGRAPHY` | `varbinary` |  | geography → BINARY(WKB), 필요 시 WKT 문자열 추출 검토 |
| `GEOMETRY` | `varbinary` |  | geometry → BINARY(WKB), 필요 시 WKT 문자열 추출 검토 |

<a id="rule-oracle"></a>

## Oracle (10.2.0.5 / 11.2.0.4 / 12.2.0.1 공통)

파일: `DDL_Oracle_10_2_0_5.py`, `DDL_Oracle_11_2_0_4.py`, `DDL_Oracle_12_2_0_1.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `NUMBER` <br>(= `DEC`, `DECIMAL`, `NUMERIC`) | `decimal(38,10)` | `decimal(18,2)` | precision 없음('NUMBER') → DECIMAL(38,10) 로 가정, 원천 확인 필요 |
| `INTEGER` <br>(= `INT`, `SMALLINT`) | `decimal(38,0)` | 같음 |  |
| `FLOAT` <br>(= `DOUBLE PRECISION`, `REAL`) | `double` |  | Oracle FLOAT 는 10진 NUMBER 계열 → DOUBLE 로 변환, 정밀도 확인 필요 |
| `BINARY_FLOAT` | `real` |  |  |
| `BINARY_DOUBLE` | `double` |  |  |
| `DATE` | `timestamp` |  | Oracle DATE 는 시분초 포함 → TIMESTAMP |
| `TIMESTAMP` | `timestamp` |  |  |
| `TIMESTAMP WITH TIME ZONE` | `timestamp with time zone` |  | Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp) |
| `TIMESTAMP WITH LOCAL TIME ZONE` | `timestamp with time zone` |  | WITH LOCAL TIME ZONE → 세션 타임존 기준 추출, 추출 시 타임존 고정 필요 / Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp) |
| `INTERVAL YEAR TO MONTH` | `varchar` |  | INTERVAL → 문자열로 적재 |
| `INTERVAL DAY TO SECOND` | `varchar` |  | INTERVAL → 문자열로 적재 |
| `CHAR` <br>(= `CHARACTER`) | `varchar` |  |  |
| `NCHAR` | `varchar` |  |  |
| `VARCHAR2` | `varchar` |  |  |
| `NVARCHAR2` | `varchar` |  |  |
| `VARCHAR` | `varchar` |  |  |
| `LONG` | `varchar` |  | LONG 은 추출 제약이 많음(테이블당 1컬럼, 일부 함수 불가) 확인 필요 |
| `CLOB` | `varchar` |  |  |
| `NCLOB` | `varchar` |  |  |
| `RAW` | `varbinary` |  |  |
| `LONG RAW` | `varbinary` |  |  |
| `BLOB` | `varbinary` |  |  |
| `BFILE` | `varchar` |  | BFILE 은 DB 밖 파일 포인터 → 내용 추출 방식 별도 검토 |
| `ROWID` | `varchar` |  |  |
| `UROWID` | `varchar` |  |  |
| `XMLTYPE` | `varchar` |  | XMLTYPE → 문자열(getClobVal)로 적재 |
| `SYS.XMLTYPE` | `varchar` |  | XMLTYPE → 문자열(getClobVal)로 적재 |

<a id="rule-sap-abap"></a>

## SAP ABAP 딕셔너리 타입

파일: `DDL_SAP_ABAP.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `CHAR` <br>(= `C`) | `varchar` |  |  |
| `NUMC` <br>(= `N`) | `varchar` |  | NUMC 는 앞자리 0 을 보존해야 하므로 문자열 |
| `DATS` <br>(= `D`) | `varchar` |  |  |
| `TIMS` <br>(= `T`) | `varchar` |  |  |
| `ACCP` | `varchar` |  |  |
| `CLNT` | `varchar` |  |  |
| `LANG` | `varchar` |  |  |
| `CUKY` | `varchar` |  |  |
| `UNIT` | `varchar` |  |  |
| `SSTRING` | `varchar` |  |  |
| `STRING` | `varchar` |  |  |
| `LCHR` | `varchar` |  |  |
| `DEC` <br>(= `P`) | `decimal(38,10)` | `decimal(18,2)` | precision 없음('DEC') → DECIMAL(38,10) 로 가정, 원천 확인 필요 |
| `CURR` | `decimal(38,10)` | `decimal(18,2)` | precision 없음('CURR') → DECIMAL(38,10) 로 가정, 원천 확인 필요 |
| `QUAN` | `decimal(38,10)` | `decimal(18,2)` | precision 없음('QUAN') → DECIMAL(38,10) 로 가정, 원천 확인 필요 |
| `INT1` | `integer` |  |  |
| `INT2` | `integer` |  |  |
| `INT4` <br>(= `I`) | `integer` |  |  |
| `INT8` | `bigint` |  |  |
| `PREC` | `integer` |  |  |
| `FLTP` <br>(= `F`) | `double` |  |  |
| `D16D` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `D34D` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `DF16_DEC` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `DF34_DEC` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `DF16_RAW` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `DF34_RAW` | `double` |  | DF16/DF34(decfloat) → DOUBLE, 정밀도 손실 가능 |
| `DATN` | `date` |  |  |
| `TIMN` | `time` |  | Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `UTCL` | `timestamp` |  |  |
| `RAW` <br>(= `X`) | `varbinary` |  |  |
| `LRAW` | `varbinary` |  |  |
| `RAWSTRING` | `varbinary` |  |  |
| `GEOM_EWKB` | `varbinary` |  |  |

<a id="rule-maximo"></a>

## IBM Maximo 속성 타입

파일: `DDL_Maximo.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `ALN` | `varchar` |  |  |
| `UPPER` | `varchar` |  | UPPER: Maximo 가 대문자로 저장하는 문자열 |
| `LOWER` | `varchar` |  | LOWER: Maximo 가 소문자로 저장하는 문자열 |
| `LONGALN` | `varchar` |  |  |
| `GL` | `varchar` |  | GL: 총계정원장 계정 문자열 (구분자 포함) |
| `CLOB` | `varchar` |  |  |
| `DATE` | `date` |  |  |
| `DATETIME` | `timestamp` |  |  |
| `TIME` | `time` |  | Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `INTEGER` <br>(= `INT`) | `integer` |  |  |
| `SMALLINT` | `integer` |  |  |
| `BIGINT` | `bigint` |  |  |
| `DECIMAL` <br>(= `NUMERIC`) | `decimal(38,10)` | `decimal(18,2)` | precision 없음('DECIMAL') → DECIMAL(38,10) 로 가정, 원천 확인 필요 |
| `AMOUNT` | `decimal(10,2)` | `decimal(18,2)` |  |
| `FLOAT` | `double` |  |  |
| `DURATION` | `double` |  | DURATION: 시간 단위 소수로 저장 (1.5 = 1시간 30분) |
| `YORN` <br>(= `YN`) | `integer` |  | YORN: 1 = 예, 0 = 아니요 (DB 에 숫자로 저장) |
| `BLOB` | `varbinary` |  |  |
| `CRYPTO` | `varbinary` |  | CRYPTO: Maximo 암호화 값 (복호화 불가 상태로 적재) |
| `CRYPTOX` | `varbinary` |  | CRYPTOX: 단방향 암호화 값 |

<a id="rule-salesforce"></a>

## Salesforce 필드 타입

파일: `DDL_Salesforce.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `TEXT` <br>(= `STRING`) | `varchar` |  |  |
| `TEXT AREA` <br>(= `TEXTAREA`) | `varchar` |  |  |
| `TEXT AREA LONG` <br>(= `LONG TEXT AREA`, `TEXT AREA (LONG)`) | `varchar` |  |  |
| `TEXT AREA RICH` <br>(= `RICH TEXT AREA`, `TEXT AREA (RICH)`) | `varchar` |  | Rich Text 는 HTML 문자열 |
| `TEXT ENCRYPTED` <br>(= `ENCRYPTEDSTRING`, `TEXT (ENCRYPTED)`) | `varchar` |  | 암호화 텍스트: API 권한에 따라 마스킹된 값으로 추출될 수 있음 |
| `EMAIL` | `varchar` |  |  |
| `PHONE` | `varchar` |  |  |
| `URL` | `varchar` |  |  |
| `PICKLIST` <br>(= `COMBOBOX`) | `varchar` |  |  |
| `PICKLIST MULTI-SELECT` <br>(= `MULTIPICKLIST`, `PICKLIST (MULTI-SELECT)`) | `varchar` |  | 다중 선택 Picklist 는 ';' 로 구분된 문자열 |
| `LOOKUP RELATIONSHIP` <br>(= `LOOKUP`, `REFERENCE`) | `varchar` |  | 참조 레코드 ID (18자리) |
| `MASTER-DETAIL RELATIONSHIP` <br>(= `MASTER-DETAIL`) | `varchar` |  | 참조 레코드 ID (18자리) |
| `EXTERNAL LOOKUP RELATIONSHIP` | `varchar` |  |  |
| `HIERARCHY` | `varchar` |  | 참조 레코드 ID (18자리) |
| `ID` | `varchar` |  | Salesforce 레코드 ID (18자리) |
| `AUTO NUMBER` <br>(= `AUTONUMBER`) | `varchar` |  |  |
| `FORMULA` | `varchar` |  | Formula 결과 타입 확인 필요, 임시로 문자열 |
| `ROLL-UP SUMMARY` <br>(= `ROLLUP SUMMARY`) | `decimal(18,0)` | `decimal(18,2)` |  |
| `NUMBER` <br>(= `DOUBLE`) | `decimal(18,0)` | `decimal(18,2)` |  |
| `CURRENCY` | `decimal(18,2)` | 같음 |  |
| `PERCENT` | `decimal(18,2)` | 같음 |  |
| `CHECKBOX` <br>(= `BOOLEAN`) | `boolean` |  |  |
| `DATE` | `date` |  |  |
| `DATE/TIME` <br>(= `DATE TIME`, `DATETIME`, `DATETIME (UTC)`) | `timestamp with time zone` |  | Salesforce 날짜/시간은 UTC / Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp) |
| `TIME` | `time` |  | Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `GEOLOCATION` <br>(= `LOCATION`) | `varchar` |  | 위치(위도/경도) 복합 필드 → 문자열, 필요 시 __Latitude__s/__Longitude__s 로 분리 |
| `ADDRESS` | `varchar` |  | 주소 복합 필드 → 문자열(JSON) |
| `INT` | `integer` |  |  |
| `LONG` | `bigint` |  |  |
| `BASE64` | `varbinary` |  |  |
| `ANYTYPE` | `varchar` |  | anyType: 값 형식 확인 필요 |

<a id="rule-db2"></a>

## IBM Db2 (대체용: EAM 엑셀이 Db2 타입일 때)

파일: `DDL_IBM_DB2.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `BOOLEAN` <br>(= `BOOL`) | `boolean` |  |  |
| `SMALLINT` | `integer` |  |  |
| `INTEGER` <br>(= `INT`) | `integer` |  |  |
| `BIGINT` | `bigint` |  |  |
| `DECIMAL` <br>(= `DEC`, `NUM`, `NUMERIC`) | `decimal(5,0)` | `decimal(18,2)` |  |
| `DECFLOAT` | `double` |  | DECFLOAT → DOUBLE(정밀도 손실 가능). 금액이면 DECIMAL(31,x) 명시 검토 |
| `REAL` | `real` |  |  |
| `DOUBLE` <br>(= `DOUBLE PRECISION`) | `double` |  |  |
| `FLOAT` | `double` |  |  |
| `CHAR` <br>(= `CHARACTER`) | `varchar` |  |  |
| `VARCHAR` <br>(= `CHAR VARYING`, `CHARACTER VARYING`) | `varchar` |  |  |
| `LONG VARCHAR` | `varchar` |  |  |
| `CLOB` <br>(= `CHARACTER LARGE OBJECT`) | `varchar` |  |  |
| `GRAPHIC` | `varchar` |  |  |
| `VARGRAPHIC` | `varchar` |  |  |
| `LONG VARGRAPHIC` | `varchar` |  |  |
| `DBCLOB` | `varchar` |  |  |
| `CHAR FOR BIT DATA` <br>(= `CHARACTER FOR BIT DATA`) | `varbinary` |  |  |
| `VARCHAR FOR BIT DATA` | `varbinary` |  |  |
| `BINARY` | `varbinary` |  |  |
| `VARBINARY` | `varbinary` |  |  |
| `BLOB` <br>(= `BINARY LARGE OBJECT`) | `varbinary` |  |  |
| `DATE` | `date` |  |  |
| `TIME` | `time` |  | Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `TIMESTAMP` | `timestamp` |  |  |
| `XML` | `varchar` |  | XML → 문자열(XMLSERIALIZE)로 적재 |

<a id="rule-mysql"></a>

## MySQL 8.4 (대체용: LAS 엑셀이 MySQL 타입일 때)

파일: `DDL_MySQL_8_4.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `BIT` | `boolean` |  |  |
| `BOOL` <br>(= `BOOLEAN`) | `boolean` |  |  |
| `TINYINT` | `integer` |  |  |
| `TINYINT UNSIGNED` | `integer` |  |  |
| `SMALLINT` | `integer` |  |  |
| `SMALLINT UNSIGNED` | `integer` |  |  |
| `MEDIUMINT` | `integer` |  |  |
| `MEDIUMINT UNSIGNED` | `integer` |  |  |
| `INT` <br>(= `INTEGER`) | `integer` |  |  |
| `INT UNSIGNED` <br>(= `INTEGER UNSIGNED`) | `bigint` |  |  |
| `BIGINT` | `bigint` |  |  |
| `BIGINT UNSIGNED` | `decimal(20,0)` | 같음 |  |
| `DECIMAL` <br>(= `DEC`, `FIXED`, `NUMERIC`) | `decimal(10,0)` | `decimal(18,2)` |  |
| `DECIMAL UNSIGNED` | `decimal(10,0)` | `decimal(18,2)` |  |
| `FLOAT` | `double` |  |  |
| `DOUBLE` <br>(= `DOUBLE PRECISION`, `REAL`) | `double` |  |  |
| `DATE` | `date` |  |  |
| `TIME` | `time` |  | MySQL TIME 은 -838:59:59~838:59:59 범위 → 24시간 초과 값 확인 필요 / Presto Iceberg time 지원 여부 확인 필요(미지원이면 TIME 처리=varchar) |
| `DATETIME` | `timestamp` |  |  |
| `TIMESTAMP` | `timestamp` |  | MySQL TIMESTAMP 는 세션 타임존 변환 → 추출 타임존 고정 필요 |
| `YEAR` | `integer` |  |  |
| `CHAR` | `varchar` |  |  |
| `VARCHAR` | `varchar` |  |  |
| `TINYTEXT` | `varchar` |  |  |
| `TEXT` | `varchar` |  |  |
| `MEDIUMTEXT` | `varchar` |  |  |
| `LONGTEXT` | `varchar` |  |  |
| `ENUM` | `varchar` |  |  |
| `SET` | `varchar` |  |  |
| `JSON` | `varchar` |  | JSON → 문자열로 적재 |
| `BINARY` | `varbinary` |  |  |
| `VARBINARY` | `varbinary` |  |  |
| `TINYBLOB` | `varbinary` |  |  |
| `BLOB` | `varbinary` |  |  |
| `MEDIUMBLOB` | `varbinary` |  |  |
| `LONGBLOB` | `varbinary` |  |  |
| `GEOMETRY` <br>(= `LINESTRING`, `POINT`, `POLYGON`) | `varbinary` |  | 공간 타입 → BINARY(WKB) |

<a id="rule-veeva"></a>

## Veeva Vault 필드 타입 (대체용: EQUIS 엑셀이 Vault 필드 타입일 때)

파일: `DDL_VeevaVault.py`

| 원천 타입 | Presto (Iceberg) | 자릿수 있을 때 (예: 18, 2) | 비고 |
|---|---|---|---|
| `STRING` | `varchar` |  |  |
| `TEXT` | `varchar` |  |  |
| `LONGTEXT` <br>(= `LONG TEXT`) | `varchar` |  |  |
| `RICHTEXT` <br>(= `RICH TEXT`) | `varchar` |  |  |
| `PICKLIST` | `varchar` |  | Picklist 는 값 이름 문자열, 다중 선택이면 콤마 구분 |
| `OBJECT` | `varchar` |  | Object 참조 → 참조 레코드 ID 문자열 |
| `PARENT_REFERENCE` | `varchar` |  |  |
| `LOOKUP` | `varchar` |  |  |
| `ID` | `varchar` |  |  |
| `ID_STRING` | `varchar` |  |  |
| `COMPONENT` | `varchar` |  |  |
| `LINK` | `varchar` |  |  |
| `FORMULA` | `varchar` |  | Formula 결과 타입 확인 필요, 임시로 문자열 |
| `NUMBER` | `double` | `decimal(18,2)` | Number 자릿수 정보 없음 → DOUBLE, 필드 설정 확인 필요 |
| `CURRENCY` | `decimal(38,6)` | `decimal(18,2)` |  |
| `PERCENT` | `decimal(38,6)` | `decimal(18,2)` |  |
| `BOOLEAN` | `boolean` |  |  |
| `YESNO` <br>(= `YES/NO`, `YES_NO`) | `boolean` |  |  |
| `DATE` | `date` |  |  |
| `DATETIME` <br>(= `DATE TIME`) | `timestamp with time zone` |  | Vault DateTime 은 UTC 기준 / Presto Iceberg timestamp with time zone 지원 여부 확인 필요(미지원이면 timestamp) |
