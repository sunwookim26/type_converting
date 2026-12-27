# type_converting

> ## ⬇️ 원천 DB · 솔루션별로 이 파일을 받으세요
>
> | 원천 DB · 솔루션 | 받을 파일 |
> |---|---|
> | Veeva Vault (메타는 Azure SQL 기준) | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | Oracle 11.2.0.4 · SAP MDG 7.0 | [`DDL_SAP_ABAP.py`](langflow_component/raw/DDL_SAP_ABAP.py) |
> | MS-SQL 2017 · STARLIMS | [`DDL_MSSQL_2017.py`](langflow_component/raw/DDL_MSSQL_2017.py) |
> | Oracle 10.2.0.5 · SAP ECC 6.0 | [`DDL_Oracle_10_2_0_5.py`](langflow_component/raw/DDL_Oracle_10_2_0_5.py) |
> | IBM DB2 11.1 · IBM Maximo | [`DDL_Maximo.py`](langflow_component/raw/DDL_Maximo.py) |
> | MS-SQL 2012 / 2019 · Syncade | [`DDL_MSSQL_2012.py`](langflow_component/raw/DDL_MSSQL_2012.py) / [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | MS-SQL 2019 · Manufacturing Excellence | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | Oracle 11.2.0.4 · Nexacro | [`DDL_Oracle_11_2_0_4.py`](langflow_component/raw/DDL_Oracle_11_2_0_4.py) |
> | MS-SQL 2019 · In house | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | MS-SQL 2019 · IdentityIQ | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | Oracle 12.2.0.1 · emro SMARTsuite 9.1 | [`DDL_Oracle_12_2_0_1.py`](langflow_component/raw/DDL_Oracle_12_2_0_1.py) |
> | MS-SQL 2019 | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
> | Salesforce | [`DDL_Salesforce.py`](langflow_component/raw/DDL_Salesforce.py) |
> | MS-SQL 2017 · AUD Platform | [`DDL_MSSQL_2017.py`](langflow_component/raw/DDL_MSSQL_2017.py) |
> | MySQL 8.4 · Law.ai (메타는 SQL Server 타입) | [`DDL_MSSQL_2019.py`](langflow_component/raw/DDL_MSSQL_2019.py) |
>
> **고르는 기준은 엑셀의 `Data Type` 칸에 적힌 타입 이름입니다.** SAP·Maximo 처럼 솔루션 타입(`CHAR`/`NUMC`, `ALN`/`UPPER` …)으로 적혀 있으면 솔루션 파일을,
> `VARCHAR2`, `nvarchar` 같은 DB 타입으로 적혀 있으면 그 DB 파일을 받으세요.
> 원천 타입 → Presto(Iceberg) 타입 변환 규칙은 [주요 변환 규칙](#원천-시스템별-주요-변환-규칙-presto-iceberg) 에 있습니다.
>
> **DDL 점검**: [`DDL_Checker.py`](langflow_component/raw/DDL_Checker.py) 를 Custom Component 로 하나 더 추가해서
> 변환 컴포넌트의 **Iceberg DDL** 출력 뒤에 연결하세요 (모든 시스템 공통, [사용법](#6-ddl-점검-컴포넌트)).
>
> **파일로 저장**: [`DDL_SaveFile.py`](langflow_component/DDL_SaveFile.py) 를 추가해서 Iceberg DDL 을 연결하면
> 내 PC 폴더(기본 `Downloads/langflow_ddl`)에 `.sql` 로 저장됩니다 (Chat Output 대신, [사용법](#7-ddl-파일-저장-컴포넌트)).
>
> Langflow 에서 Custom Component 를 추가하고, Code 창 내용을 지운 뒤 파일 내용을 통째로 붙여 넣고 저장하세요.
> 타입 변환 규칙은 파일마다 고정되어 있습니다. 별도 설치도 필요 없습니다.
> 컴포넌트의 **카탈로그**와 **원천 시스템 코드 (스키마)** 를 직접 입력하세요. `{카탈로그}.{시스템}.{테이블}` 로 만들어지고, 하나라도 비우면 오류가 나서 다음 노드로 넘어가지 않습니다.
> 원천 DDL / Iceberg DDL 은 **텍스트(Message)** 로 출력됩니다.

Langflow 에서 파싱한 엑셀(원천 시스템 테이블/컬럼 정의)을 받아

1. **원천 기준 DDL** (원천 DBMS 문법)
2. **Apache Iceberg DDL** (watsonx.data Presto 기준, 맨 앞에 공통 적재 컬럼 4개 추가)
3. **매핑 리포트** (컬럼별 변환 결과, 확인사항, 제외 내역)

를 만듭니다.

> ⚠️ 고객사 엑셀, 산출 DDL, 리포트는 이 저장소에 커밋하지 마세요. `.gitignore` 에 `*.xlsx`, `*.csv`, `out/` 이 막혀 있습니다.

---

## 사용 방법

### 1. 플로우 구성

```
[File 노드 (엑셀 업로드)] ──▶ [Iceberg DDL · <원천 시스템>] ──▶ Iceberg DDL (텍스트) ──▶ Chat Output 등
                                                          ├──▶ 원천 DDL (텍스트)
                                                          └──▶ 매핑 리포트 (표)
```

- 엑셀을 읽는 노드(File 등)는 앞에 꼭 있어야 합니다. 이 컴포넌트는 파일을 직접 열지 않습니다.
- 그 출력이 표(DataFrame) / Data / 텍스트(CSV·TSV·마크다운 표) 중 무엇이든 그대로 연결하면 됩니다.
  연결이 안 되거나 "메타데이터 행이 없습니다" 오류가 나면 중간에 Parser 노드를 넣어 텍스트로 바꿔 연결하세요.
- 원천 시스템이 여러 개면 시스템별 컴포넌트를 각각 추가합니다 (이름이 달라서 함께 써도 충돌하지 않습니다).

### 2. 엑셀 형식

1행이 헤더이고, 한 행 = 한 컬럼입니다.

| Schema | Table | Column | Data Type | Max Length | Precision | Scale | PK(Y/N) | Nullable(Y/N) |
|---|---|---|---|---|---|---|---|---|
| dbo | TB_ORDER | ORDER_ID | bigint | | 19 | 0 | Y | N |
| dbo | TB_ORDER | ORDER_NO | varchar | 20 | | | Y | N |
| dbo | TB_ORDER | AMT | decimal | | 18 | 2 | N | Y |
| dbo | TB_ORDER | ORDER_DT | datetime2 | | 27 | 7 | N | Y |
| dbo | TB_ORDER | ETC | | | | | N | Y |

| 헤더 | 필수 | 쓰임 |
|---|---|---|
| **Table** | ✅ | 비어 있는 행은 제외 |
| **Column** | ✅ | 비어 있는 행은 제외 |
| **Data Type** | ✅ | 비어 있으면 그 컬럼은 DDL 에서 제외. 테이블의 모든 컬럼이 비어 있으면 테이블 제외 |
| Schema | | 원천 DDL 의 `스키마.테이블` (Iceberg 이름에는 안 씀 — 아래 "원천 시스템 코드" 입력값 사용) |
| Max Length | | 문자/바이너리 길이. `-1` 또는 `MAX` 는 `(MAX)` |
| Precision | | 숫자 전체 자릿수. 날짜형은 소수초 자릿수 (아래 참고) |
| Scale | | 숫자 소수 자릿수 |
| PK(Y/N) | | `Y` 면 PK (원천 DDL 에 PRIMARY KEY, Iceberg DDL 엔 주석) |
| Nullable(Y/N) | | `N` 이면 원천 DDL 에 `NOT NULL` (PK 컬럼은 항상 NOT NULL). Iceberg DDL 에는 반영 안 함 |

- 헤더 이름은 대소문자·공백을 구분하지 않습니다 (`Data Type` = `data type` = `DATA_TYPE`).
  Table / Column / Data Type 은 영문 헤더만 인식합니다 (`테이블명`, `컬럼명`, `데이터타입` 등 한글 헤더는 인식하지 않음).
- **Table, Column, Data Type 헤더 자체가 없으면** 오류가 납니다. 헤더 이름이 다르면 고급 옵션 "헤더 매핑(JSON)" 으로 지정하세요.
- 타입에 `varchar(100)`, `NUMBER(10,2)` 처럼 괄호가 붙어 있으면 Max Length / Precision / Scale 보다 그걸 우선합니다.
- **Data Type** 이 `#N/A`, `N/A` (대소문자 무시) 면 빈 칸으로 보고 그 컬럼을 제외합니다 (다른 칸은 그대로).
- Max Length 가 비어 있으면 문자형은 Precision 을 길이로 씁니다.
- 날짜형 소수초: Precision 이 9 이하면 Precision, 비었거나 9 보다 크면 Scale (MS-SQL `datetime2` = 27,7 / Oracle `TIMESTAMP(6)` = Scale 6).
- **Table 셀을 병합한 엑셀**이면 Table 이 빈 행이 제외됩니다. 이때는 고급 옵션 "빈 Table 은 윗 행 이어쓰기" 를 켜세요.

### 3. 옵션

| 옵션 | 설명 |
|---|---|
| **카탈로그** | **필수 입력.** 테이블을 만들 Iceberg 카탈로그 이름 |
| **원천 시스템 코드 (스키마)** | **필수 입력.** 소문자로 바뀌어 스키마가 됨 |
| (고급) 테이블명 접두어 | 예) `lz_ora_` |
| (고급) 타겟 엔진 | `presto`(기본) / `spark` |
| (고급) TIME 처리 / 타임존 timestamp 처리 | Presto 가 Iceberg time·timestamptz 를 지원하지 않으면 `varchar` / `timestamp` |
| (고급) 추가 테이블 속성 | 한 줄에 `key=value`. 예) `location=s3a://bucket/raw`. `partitioning=...` 을 쓰면 기본 `base_dt` 파티션 대신 그 값이 들어감 |
| (고급) 헤더 매핑(JSON) | 예) `{"table": "TBL_NM", "column": "COL_NM", "type": "DATA_TYPE", "length": "LEN"}` |
| (고급) 대상 테이블 | 콤마 구분, 비우면 전체 |
| (고급) 빈 Table 은 윗 행 이어쓰기 | 병합 셀 엑셀용 (기본 꺼짐) |
| (고급) 공통 적재 컬럼 추가 | Iceberg DDL 맨 앞에 아래 4개 추가 (기본 켜짐) |
| (고급) base_dt 파티션 | Iceberg DDL 에 `partitioning = ARRAY['base_dt']` 추가 (기본 켜짐). 공통 적재 컬럼을 끄면 적용 안 됨 |
| (고급) 컬럼 COMMENT 에 원천 타입 | 기본 켜짐. 원천 DDL 과 같은 표기로 `COMMENT 'src: ALN(100)'` 처럼 넣음 (예: `YORN` → `integer` 라도 원래 예/아니요 값인 걸 알 수 있음, 공통 적재 컬럼에는 안 붙음) |
| (고급) 이름 소문자 변환 / 이름 정리 / IF NOT EXISTS | |

테이블 이름 규칙: **`{카탈로그}.{원천 시스템 코드 소문자}.{테이블명 소문자}`**
예) 카탈로그 `my_catalog`, 시스템 코드 `ABC`, 테이블 `TABLE_TEMP` → `my_catalog.abc.table_temp`

- 카탈로그와 시스템 코드는 영문으로 시작하고 영문·숫자·밑줄(`_`)만 쓸 수 있습니다. 버전이 붙은 시스템은 `ABC 1.0` 대신 `abc1` 로 입력합니다.
- 둘 중 하나라도 비어 있거나 쓸 수 없는 글자가 있으면 오류가 나고, 원천 DDL · Iceberg DDL · 매핑 리포트 모두 만들지 않습니다.

### 공통 적재 컬럼

모든 **Iceberg DDL** 의 맨 앞에 아래 컬럼이 붙고, 그 뒤에 원천 컬럼이 옵니다. 원천 테이블에는 없는 컬럼이므로 **원천 DDL 에는 넣지 않습니다.**

| 컬럼 | 타입 | 내용 |
|---|---|---|
| `btch_id` | varchar | 배치 ID |
| `base_dt` | date | 기준일 (파티션 컬럼) |
| `ld_dtm` | timestamp | 적재 일시 |
| `src_sys_cd` | varchar | 원천 시스템 코드 |

- 원천 컬럼 이름이 이 중 하나와 같으면 매핑 리포트 `확인사항` 에 경고가 나옵니다 (DDL 에 같은 컬럼이 두 번 들어가므로 원천 컬럼명 변경 필요).
- 컬럼을 바꾸려면 `ddlconv/core.py` 의 `AUDIT_COLUMNS` 만 고치고 파일을 다시 생성하면 됩니다.

### 4. 결과 예 (MS-SQL, 위 엑셀, 카탈로그 `my_catalog`, 시스템 코드 `ABC`)

**원천 DDL**

```sql
CREATE TABLE dbo.TB_ORDER (
    ORDER_ID BIGINT NOT NULL,
    ORDER_NO VARCHAR(20) NOT NULL,
    AMT DECIMAL(18,2),
    ORDER_DT DATETIME2(7),
    CONSTRAINT PK_TB_ORDER PRIMARY KEY (ORDER_ID, ORDER_NO)
);
```

**Iceberg DDL** (원천 DDL 도 맨 위에 같은 요약이 붙습니다. SQL 주석이라 그대로 실행해도 됩니다)

```sql
-- 총 테이블 1개 | 생성 1개 | 제외 0개
-- 제외 테이블: 없음

-- 원천 PK: order_id, order_no (Iceberg/Presto 는 PK 제약 미지원, 참고용)
CREATE TABLE IF NOT EXISTS my_catalog.abc.tb_order (
    btch_id varchar,
    base_dt date,
    ld_dtm timestamp,
    src_sys_cd varchar,
    order_id bigint COMMENT 'src: BIGINT',
    order_no varchar COMMENT 'src: VARCHAR(20)',
    amt decimal(18,2) COMMENT 'src: DECIMAL(18,2)',
    order_dt timestamp COMMENT 'src: DATETIME2(7)'
)
WITH (
    format = 'PARQUET',
    partitioning = ARRAY['base_dt']
);
```

**매핑 리포트 / 상태 표시**

```
테이블 1개 / 컬럼 4개 변환, 확인 필요 컬럼 1개, 제외: 테이블 0개 / 행·컬럼 1개 (리포트 '(제외)' 참고)
```

| 컬럼명 | 타겟타입 | 확인사항 |
|---|---|---|
| ORDER_DT | timestamp | 소수초 7자리 → Iceberg 는 마이크로초(6자리)까지 보존, 나머지 절삭 |
| ETC | (제외) | Data Type 없음 → DDL 에서 제외 |

`확인사항` 이 있는 컬럼은 꼭 검토하세요 (정밀도 손실, 매핑 없는 타입 등).

### 6. DDL 점검 컴포넌트

```
[File] ──▶ [Iceberg DDL · <원천 시스템>] ──(Iceberg DDL)──▶ [Iceberg DDL 점검] ──▶ 점검 결과 (텍스트)
                                                                              ├─▶ 점검 표 (표)
                                                                              └─▶ DDL (텍스트)
```

변환 결과를 실행하기 전에 문제를 잡아냅니다. 손으로 고친 DDL 을 넣어도 됩니다.

| 수준 | 점검 내용 |
|---|---|
| **오류** | 같은 이름의 테이블이 두 번 나옴 (다른 스키마의 같은 테이블명, 대소문자만 다른 테이블명) |
| | 한 테이블 안에 같은 컬럼명 (대소문자만 다른 컬럼, 공통 적재 컬럼과 겹치는 원천 컬럼) |
| | Iceberg 에 없는 타입 (`tinyint`, `smallint`, `char`, 모르는 타입), `decimal` 자릿수 1~38 범위 밖, scale > precision |
| | 따옴표 없는 예약어(`order` 등)·특수문자 이름, PRIMARY KEY 같은 제약 조건, 괄호가 안 닫히는 등 구문 오류 |
| **경고** | 공통 적재 컬럼(`btch_id`, `base_dt`, `ld_dtm`, `src_sys_cd`)이 맨 앞에 순서대로 없음 |
| | `varchar(n)`(Iceberg 는 길이 없음), 자릿수 없는 `decimal`, `timestamp(n)` 처럼 정밀도를 붙인 표기 |
| **참고** | `time`/`timestamp with time zone`(엔진 지원 확인), 한글·공백 이름, 카탈로그·스키마 생략, `IF NOT EXISTS`·`WITH (format)` 없음 |

| 옵션 | 설명 |
|---|---|
| 공통 적재 컬럼 확인 | 기본 켜짐 |
| (고급) 참고 항목도 표시 | 기본 켜짐 |
| (고급) 오류 있는 테이블은 DDL 출력에서 제외 | 켜면 `DDL` 출력에 오류 없는 테이블만 남음 (실행용으로 바로 쓸 때) |

점검 결과 예)

```
❌ 테이블 3개 / 컬럼 15개 점검 · 오류 1 · 경고 0 · 참고 0

[오류] 1건
- iceberg_data.raw.t_a: 같은 이름의 테이블이 이미 있음 ('iceberg_data.raw.t_a') → IF NOT EXISTS 로 무시되거나 데이터가 섞임
```

### 7. DDL 파일 저장 컴포넌트

Chat Output 은 긴 DDL 을 보기 불편해서, 결과를 파일로 저장하는 컴포넌트입니다.
**Langflow 가 돌아가는 PC 에 저장**되므로 localhost 로 쓰는 경우에 맞습니다.

```
[Iceberg DDL · <원천 시스템>] ─(Iceberg DDL)─▶ [DDL 파일 저장] ─▶ 저장 결과 (저장된 경로)
                              └(매핑 리포트)─▶ (고급) 저장할 표 → 같은 이름의 .csv
```

| 옵션 | 기본값 | 설명 |
|---|---|---|
| 저장할 텍스트 | | Iceberg DDL / 원천 DDL / 점검 결과 등 연결 |
| 저장 폴더 | `내 PC\Downloads\langflow_ddl` | 없으면 만듦. 예) `C:\work\ddl` |
| 파일 이름 | `iceberg_ddl.sql` | 예) `abc_iceberg_ddl.sql` |
| 파일 이름에 날짜·시간 붙이기 | 켜짐 | `iceberg_ddl_20261216_153000.sql` (덮어쓰기 방지) |
| (고급) 저장할 표 | | 매핑 리포트 연결 → `.csv` (엑셀에서 한글 안 깨지게 UTF-8 BOM) |

- DDL 은 UTF-8 로 저장됩니다. VS Code·메모장에서 열면 됩니다.
- 출력 "저장 결과" 에 저장된 전체 경로와 CREATE TABLE 개수가 나옵니다.
- 여러 개(원천 DDL + Iceberg DDL)를 저장하려면 이 노드를 하나 더 놓고 파일 이름을 다르게 하세요.

### 5. 코드가 업데이트되면

GitHub 에서 해당 시스템 파일을 다시 받아 Code 창에 통째로 다시 붙여 넣고 저장합니다.

### 문제 해결

| 증상 | 조치 |
|---|---|
| 저장 시 `No module named 'langflow.xxx'` | Langflow 버전에 따라 import 경로가 다릅니다. 에러 메시지와 버전을 알려 주세요 |
| `필수 헤더를 못 찾음` | 엑셀에 Table / Column / Data Type 헤더가 있는지 확인, 이름이 다르면 헤더 매핑(JSON) |
| `메타데이터 행이 없습니다` | 엑셀 파싱 노드 출력이 비었는지, 연결한 출력 포트가 맞는지 확인 |
| 테이블/컬럼이 DDL 에 안 나옴 | 리포트에서 `(제외)` 행의 사유 확인 (Table·Column·Data Type 빈칸, Data Type `#N/A`, 병합 셀) |
| 타입이 varchar 로 나오고 `매핑 없는 타입` 경고 | 해당 원천의 매핑 규칙 추가 필요 (`ddlconv/core.py` 의 `*_RULES`) |

---

## Bronze 논리설계 → 검증 · DDL

Bronze 논리설계 엑셀(Schema, Table, Column, Sort, PK_YN, FK_YN, Nullable, DataType, Length, Precision, Scale)을
Presto Iceberg 기준으로 검증하고 DDL 을 만드는 컴포넌트는 [`langflow_component/bronze`](langflow_component/bronze) 에 있습니다.

## 원천 시스템별 주요 변환 규칙 (Presto Iceberg)

| 원천 | 주요 규칙 |
|---|---|
| 공통 | 모든 문자형 → `varchar` (Iceberg 는 길이 제약 없음), `tinyint`/`smallint` → `integer`, decimal precision 38 초과 → 38 + 경고, 매핑 없는 타입 → `varchar` + 경고 |
| Oracle 10.2.0.5 / 11.2.0.4 / 12.2.0.1 | `NUMBER(p,s)` → `decimal(p,s)`, 자릿수 없는 `NUMBER` → `decimal(38,10)` + 경고, `DATE` → `timestamp`(시분초 포함), `CLOB` → `varchar`, `BLOB`/`RAW` → `varbinary` |
| MS-SQL 2012 / 2017 / 2019 | `bit` → `boolean`, `money` → `decimal(19,4)`, `datetime2(7)` → `timestamp` + 소수초 절삭 경고, `datetimeoffset` → `timestamp with time zone`, `timestamp`(rowversion) → `varbinary`, `uniqueidentifier` → `varchar` |
| IBM DB2 | 자릿수 없는 `DECIMAL` → `decimal(5,0)`, `DECFLOAT` → `double` + 경고, `GRAPHIC`/`VARGRAPHIC` → `varchar`, `CHAR FOR BIT DATA` → `varbinary` |
| MySQL 8.4 | `int unsigned` → `bigint`, `bigint unsigned` → `decimal(20,0)`, `tinyint(1)` → `integer` + boolean 검토 경고, `json`/`enum`/`set` → `varchar` |
| Veeva Vault | `String`/`Picklist`/`Object` → `varchar`, 자릿수 있는 `Number` → `decimal`, 자릿수 없으면 `double` + 경고, `DateTime` → `timestamp with time zone`(UTC) |
| IBM Maximo | `ALN`/`UPPER`/`LOWER`/`LONGALN`/`GL`/`CLOB` → `varchar`, `DATETIME` → `timestamp`, `DATE` → `date`, `TIME` → `time`, `DECIMAL` → `decimal(Max Length, Scale)`, `AMOUNT` → `decimal(Max Length, Scale)`(비면 10,2), `INTEGER`/`SMALLINT`/`YORN`(1/0) → `integer`, `BIGINT` → `bigint`, `FLOAT`/`DURATION` → `double`, `BLOB`/`CRYPTO`/`CRYPTOX` → `varbinary`. 원천 DDL 은 참고용 |
| Salesforce | `Text`/`Text Area`/`Picklist`/`Email`/`Phone`/`URL`/`Auto Number`/`Formula` → `varchar`, `Lookup`/`Master-Detail`/`id` → `varchar`(18자리 ID), `Number(16, 2)` → `decimal(18,2)`(화면 표기는 정수부+소수부), `Currency`/`Percent` → `decimal`, `Checkbox` → `boolean`, `Date` → `date`, `Date/Time` → `timestamp with time zone`(UTC). API 표기(`string`, `reference`, `double`, `boolean`, `datetime` …)도 인식. 원천 DDL 은 참고용 |
| SAP (ABAP 타입) | `CHAR`/`UNIT`/`CUKY`/`CLNT`/`LANG` → `varchar`, `NUMC` → `varchar`(앞자리 0 보존), `DATS`/`TIMS` → `varchar`(`00000000` 같은 값 때문에), `DEC`/`CURR`/`QUAN` → `decimal(Max Length, Scale)`, `INT1`/`INT2`/`INT4` → `integer`, `INT8` → `bigint`, `FLTP` → `double`. 원천 DDL 은 참고용 |

같은 DBMS 의 버전별 파일(Oracle 10g/11g/12c, MS-SQL 2012/2017/2019)은 현재 같은 규칙을 씁니다.
버전별로 달리 처리할 타입이 생기면 해당 파일만 따로 바꿀 수 있습니다.

---

## 구조 / 수정 방법

| 경로 | 내용 |
|---|---|
| `langflow_component/raw/DDL_*.py` | **Langflow 에 붙여 넣는 파일** (원천 시스템별 변환 + `DDL_Checker.py` 점검, 자동 생성) |
| `langflow_component/bronze/` | Bronze 논리설계 검증 · DDL ([README](langflow_component/bronze/README.md)) |
| `langflow_component/DDL_SaveFile.py` | DDL 파일 저장. raw 와 bronze 에서 같이 씀 (직접 작성) |
| `ddlconv/checker.py` | DDL 점검 로직 |
| `langflow_component/raw/checker_template.py` | 점검 컴포넌트 클래스 |
| `ddlconv/core.py` | 변환 로직 전체 (헤더 인식, 제외 규칙, 타입 매핑 `*_RULES`) |
| `langflow_component/raw/component_template.py` | Langflow 컴포넌트 클래스 (입력/출력 정의) |
| `tools/build_langflow_component.py` | 위 두 파일 + 시스템 목록(`SYSTEMS`)으로 `DDL_*.py` 생성 |
| `ddlconv/__main__.py` | Langflow 없이 로컬에서 돌려보는 CLI |

수정 후에는 파일을 다시 생성합니다.

```bash
python tools/build_langflow_component.py
python -m unittest discover -s tests -v
```

### 로컬 CLI (선택)

```bash
pip install openpyxl
python -m ddlconv -i meta.xlsx -s oracle --catalog iceberg_data --schema raw -o out
python -m ddlconv --list-sources
```
