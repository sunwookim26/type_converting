# Bronze 논리설계 → 검증 · Iceberg(Presto) DDL (Langflow)

> **붙여 넣을 파일**
> - [`01_Bronze_ExcelReader.py`](01_Bronze_ExcelReader.py) — 설계 엑셀 템플릿 읽기 (시트 3개를 표 하나로)
> - [`Bronze_Validator.py`](Bronze_Validator.py) — 데이터타입·이름 검증
> - [`Bronze_ValidationCSV.py`](Bronze_ValidationCSV.py) — 검증 문제 목록을 `테이블, 컬럼, 오류사유` CSV 로 저장
> - [`02_Bronze_DDL.py`](02_Bronze_DDL.py) — Iceberg(Presto) DDL 생성
> - [`99_check_column_exception.py`](99_check_column_exception.py) — DDL 에서 빠진 컬럼·테이블 목록을 텍스트로 정리
> - 파일 저장은 [`../DDL_SaveToSql.py`](../DDL_SaveToSql.py) 를 씁니다.
>
> 각각 Langflow **Custom Component** 를 추가하고 Code 창 내용을 지운 뒤 통째로 붙여 넣고 **Check & Save**.
> `*_template.py` 는 개발용이라 붙여 넣지 않습니다.

## 플로우

```
① 검증
[Bronze 설계 엑셀 읽기] ──(설계 데이터)──▶ [Bronze 데이터타입 검증] ──(문제 목록)──▶ [Bronze 검증 결과 CSV]

② DDL
[Bronze 설계 엑셀 읽기] ──(설계 데이터)──▶ [Bronze Iceberg DDL] ──(DDL)──▶ [DDL 파일 저장]

③ 제외 목록 (선택)
[Bronze Iceberg DDL] ──(DDL)──▶ [Bronze DDL 제외 목록] ──(제외 목록)──▶ [DDL 파일 저장] (파일 이름: column_exception.txt)
```

- 엑셀은 첫 노드의 **설계 엑셀 파일** 칸에 템플릿 원본을 그대로 올립니다. Read File 노드는 쓰지 않습니다.
- DDL 컴포넌트도 안에서 같은 검증을 합니다. 만들지 않은 테이블과 뺀 컬럼은 이유와 함께 SQL 주석에 적습니다 (아래 "DDL 주석").
- 시트를 직접 정리한 엑셀을 Read File 로 읽어 연결하는 예전 방식도 그대로 됩니다 (아래 "합쳐진 표의 형식").

## 설계 엑셀 템플릿

모든 시트는 **1행이 헤더, 2행부터 데이터**입니다. 정렬(가운데 맞춤 등)이나 색은 상관없고, 세로로 병합된 칸은 병합된 모든 행에 같은 값이 있는 것으로 읽습니다. 열은 헤더 이름으로 찾습니다 (공백·줄바꿈·칼럼/컬럼 차이는 무시).

**칼럼정의** (A~M열만 읽고 N열부터는 읽지 않음)

| 열 | 헤더 | 쓰는 곳 |
|---|---|---|
| A | 테이블명(한글) | 테이블 COMMENT. 헤더나 값이 없어도 DDL 은 만듦 |
| B | 테이블명(영문) | 테이블명 |
| C | 속성순번 | 컬럼 순서 |
| E | 칼럼명(영문) | 컬럼명 |
| G | PK 여부 | 테이블 COMMENT |
| I | NULL 허용 | `NOT NULL` (옵션을 켤 때만) |
| J | 데이터 타입 | 표준 타입 → Presto Iceberg 타입 |
| L, M | 정밀도, 스케일 | decimal 자릿수. 둘 다 비면 `decimal(38,18)`, 하나만 비면 오류. K열 길이는 DDL 에 쓰지 않음 |

**테이블정의** (A~E열)

| 열 | 헤더 | 쓰는 곳 |
|---|---|---|
| A | 주제영역(대) | 스키마 (아래 표의 영문으로 바꿈) |
| D | 테이블명(영문) | 칼럼정의의 테이블명(영문)과 연결 (대소문자 무시) |

| 주제영역(대) | 스키마 |
|---|---|
| 공통 마스터 | `mst` |
| 제품 개발 | `dev` |
| 제품 제조 | `mfg` |
| 품질 관리 | `qms` |
| 자산 관리 | `asst` |
| 자재 관리 | `mat` |
| 영업 배송 | `sld` |
| 재무 회계 | `fin` |

- 띄어쓰기까지 완전히 같아야 합니다. 칸 앞뒤의 공백만 무시합니다.
- 표에 없는 값은 `존재하지 않는 주제영역` 오류로 보고 DDL 을 만들지 않습니다.
- 주제영역을 추가하거나 바꾸려면 `bronzeddl/excel.py` 의 `SUBJECT_SCHEMA` 를 고치고 다시 생성합니다. Langflow 에서 급히 바꿀 때는 `01_Bronze_ExcelReader.py` 코드 위쪽의 같은 이름을 고쳐도 됩니다.

**매핑정의** (A~S열)

| 열 | 헤더 | 쓰는 곳 |
|---|---|---|
| B | 테이블명(영문) | 칼럼정의의 테이블명(영문)과 연결 (대소문자 무시) |
| E | 칼럼명(영문) | 칼럼정의의 칼럼명(영문)과 연결 (대소문자 무시) |
| Q | 원천테이블 | COMMENT |
| R | 원천칼럼(복수 허용) | COMMENT |
| S | 변환 설명 | 원천칼럼이 비었을 때의 COMMENT |

- COMMENT 는 `원천테이블.원천칼럼` 입니다. **원천칼럼이 비어 있으면 `원천없음-{변환 설명}`** 을 넣습니다. 변환 설명도 비어 있으면 `원천없음` 입니다.
- 원천칼럼 칸에 여러 개를 적었으면 적힌 그대로 넣습니다 (예: `TB_CUST.FIRST_NM, LAST_NM`). 줄바꿈은 쉼표로 바꿉니다.
- 같은 컬럼이 여러 행이면 모두 이어 붙입니다 (예: `TB_A.X, TB_B.Y`).
- 매핑정의에 아예 없는 컬럼은 COMMENT 를 넣지 않고 **읽기 결과** 에 이름을 적습니다.
- 헤더 이름이 다르면 위 열 위치로 읽고, 그 사실을 **읽기 결과** 에 적습니다.

**공통**

- 테이블정의에 없는 테이블, 주제영역(대)가 비었거나 위 8개에 없거나 서로 다르게 두 번 적힌 테이블은 스키마를 정할 수 없어 DDL 을 만들지 않습니다. SQL 맨 위 주석과 **읽기 결과** 출력에 이름이 나옵니다.
- **속성순번, 데이터 타입, 칼럼명(영문)** 이 비었거나, decimal 인데 정밀도와 스케일 중 하나만 빈 컬럼은 그 컬럼만 빼고 DDL 을 만듭니다. PK 여부, NULL 허용, 길이는 비어 있어도 됩니다.
- **decimal 인데 정밀도와 스케일이 둘 다 비어 있으면** `decimal(38,18)` 로 만듭니다 (길이가 있어도). 어떤 컬럼인지는 검증의 **[참고]** 에 나옵니다. 기본값을 바꾸려면 `bronzeddl/core.py` 의 `DECIMAL_DEFAULT` 를 고치고 다시 생성합니다.
- 시트나 헤더가 없거나 파일을 열 수 없으면(문서 보안, 암호, `.xls`) 오류가 나고 멈춥니다.
- 시트 이름이 다르면 고급 옵션에서 바꿉니다.

## DDL 주석

```sql
-- ===== DDL 을 만들지 않은 테이블 3개 =====
-- pur_po : 스키마명 없음
-- loc_rltn : 맵핑된 스키마명 없음
-- itm_grp : 존재하지 않는 주제영역

-- rmk : 속성순번 없음 (컬럼 제외)
CREATE TABLE IF NOT EXISTS my_catalog.sld.brz_order (
    ...
    order_id bigint COMMENT '원천없음-채번',
    order_amt decimal(18,2) COMMENT 'TB_ORD.AMT'
)
COMMENT '주문 / PK : order_id, order_dtm'
WITH (
    ...
```

- **맨 위**: DDL 을 만들지 않은 테이블과 이유. 주제영역(대)가 빈칸이면 `스키마명 없음`, 테이블정의에 없으면 `맵핑된 스키마명 없음`, 8개에 없는 값이면 `존재하지 않는 주제영역` 입니다.
- **테이블명(한글)과 PK**: 주석이 아니라 **테이블 COMMENT** 에 `한글명 / PK : 컬럼1, 컬럼2` 로 넣습니다. 한글명은 첫 행에만 적혀 있어도 되고, 행마다 다르면 첫 값을 쓰고 검증에서 경고합니다. 한글명이 없으면 `PK : ...` 만 넣고 **읽기 결과** 에 이름을 적습니다. PK 가 없으면 `PK : 없음`, 빠진 컬럼이 PK 면 `key2(제외됨)` 으로 적습니다. 만든 뒤에는 `SHOW CREATE TABLE` 로 봅니다.
- 엑셀 읽기를 거치지 않고 스키마를 직접 넣은 표를 연결했을 때만: 스키마에 한글이 한 글자라도 있으면 `***스키마명 영문 선언 필요!!` 를, 영문이라도 공백이나 특수문자가 있으면(`Sales Order`, `S&OP`) `***스키마명 공백/특수문자 수정 필요!!` 를 넣습니다. 스키마 이름을 고친 뒤 실행하세요.
- 뺀 컬럼은 `컬럼명 : 이유 (컬럼 제외)` 로 적습니다. 칼럼명(영문)이 없으면 엑셀 행 번호로 적습니다.

### 검증 결과 CSV

`Bronze 검증 결과 CSV` 는 검증의 **문제 목록** 을 받아 3열 CSV 로 저장합니다 (엑셀에서 한글이 안 깨지는 UTF-8 BOM).

| 테이블 | 컬럼 | 오류사유 |
|---|---|---|
| brz_cust | grade | 'smallint': Presto Iceberg 타입이 아님 → integer |
| brz_cust | | 정상 컬럼이 하나도 없음 (모든 컬럼이 오류이거나 빈칸) → 테이블 제외 |
| brz_order | order_amt | decimal 정밀도 없음 → 컬럼 제외 |
| brz_order | reg_dtm | [경고] 표준 타입 아님: datetime → timestamp 로 변환 |

- 오류 먼저, 그다음 경고 (`[경고]` 를 앞에 붙임). 참고는 넣지 않습니다.
- 테이블명에는 스키마를 붙이지 않습니다. 테이블 전체 문제는 컬럼이 빈칸입니다.
- 저장 폴더는 Langflow 가 돌아가는 PC 기준 (기본 `Downloads/langflow_ddl`), 파일 이름 뒤에 날짜·시간을 붙여 덮어쓰지 않습니다.

## 제외 목록

`99_check_column_exception.py` 는 DDL 주석에서 빠진 것만 뽑아 텍스트로 정리합니다.

```
DDL 제외 목록: 컬럼 2개 / 테이블 3개

[컬럼 제외] 2개  (테이블명 - 컬럼명 : 이유)
ord_mst - rmk : 속성순번 없음
ord_mst - stat_cd : 데이터 타입 없음

[테이블 제외] 3개  (테이블명 : 이유)
pur_po : 스키마명 없음
loc_rltn : 맵핑된 스키마명 없음
itm_grp : 존재하지 않는 주제영역
```

- 칼럼명(영문)이 없는 컬럼은 컬럼명 자리에 엑셀 행 번호가 나옵니다 (`ord_mst - 엑셀 7행 : 칼럼명(영문) 없음`).
- 저장해 둔 `.sql` 내용을 **DDL** 칸에 직접 붙여 넣어도 됩니다.

## 합쳐진 표의 형식

`Bronze 설계 엑셀 읽기` 가 만드는 표이고, 검증과 DDL 컴포넌트가 읽는 형식입니다.

1행 헤더, 컬럼 한 개당 한 행. 헤더는 공백·`_`·대소문자를 무시하고 비교합니다.

| 헤더 | 필수 | 쓰는 곳 |
|---|---|---|
| `Schema` | ✔ | 스키마. 비어 있으면 그 테이블은 오류 |
| `Table` | ✔ | 테이블명 |
| `Column` | ✔ | 컬럼명 |
| `Sort` | | 컬럼 순서. 빈 컬럼은 빠짐. 표 전체에 값이 하나도 없으면 엑셀 행 순서 |
| `PK_YN` | | 테이블 COMMENT 에 `PK : ...`. PK 인데 Nullable = Y, 실수형이면 경고 |
| `FK_YN` | | DDL 에 쓰지 않음 (Iceberg/Presto 는 FK 제약 없음). 읽기만 함 |
| `Nullable` | | `Y`/`N`. 기본은 DDL 에 반영 안 함. 옵션을 켜면 `N` → `NOT NULL` |
| `DataType` | ✔ | Presto 타입 (`varchar`, `bigint`, `decimal`, `timestamp` …) |
| `Length` | | DDL 에 쓰지 않음 (Iceberg varchar 는 길이 없음). decimal 의 자릿수로도 쓰지 않음 |
| `Precision`, `Scale` | | decimal 자릿수. `decimal(18,2)` 처럼 DataType 에 적어도 됨 |

한글 헤더(테이블명, 컬럼명, 데이터타입, 순번, 길이, Null여부 …)도 인식합니다. 다른 이름이면 고급 옵션 **헤더 매핑(JSON)**: `{"table": "TBL_NM", "column": "COL_NM", "type": "TYPE", "sort": "SEQ"}`

## 검증 내용

**오류** — 해당 컬럼(기본: 테이블 전체)을 DDL 에서 제외

| 구분 | 내용 |
|---|---|
| 타입 | Presto 표기가 아니거나 Iceberg 에 없는 타입 + 바꿀 타입 안내: `string`/`nvarchar2`/`text` → varchar, `tinyint`/`smallint` → integer, `float` → real/double, `number`/`numeric` → decimal, `bool` → boolean, `blob` → varbinary, `json` → varchar 등 |
| | 모르는 타입, `bigint(20)` 처럼 괄호를 받지 않는 타입에 괄호 |
| decimal | **Precision, Scale 중 하나만 빈칸이거나, Precision 이 0 이거나, 숫자가 아님 → 그 컬럼만 제외.** Precision 1~38 밖, Scale 0~Precision 밖, 정수가 아님 |
| 이름 | 한글·공백·특수문자, 숫자로 시작 (스키마명은 경고), Presto 예약어(`order`, `select`, `table` …) |
| 중복 | 같은 테이블 안의 컬럼명 중복(대소문자 무시), 시스템 컬럼 4개와 이름이 겹침 |
| 누락 | Schema/Table 빈칸, 필수 헤더 없음 |

**경고** — 자동으로 고치거나 그대로 생성

| 입력 | 처리 |
|---|---|
| `varchar(20)` | `varchar` (Iceberg 문자열은 길이 없음) |
| `timestamp(6)` | `timestamp` (마이크로초 고정) |
| 대문자 이름 `Order_Dt` | `order_dt` |
| `decimal(10,2)` 인데 Precision/Scale 열은 12,2 | DataType 값 `decimal(10,2)` |
| 직접 넣은 스키마에 한글·공백·특수문자, 숫자로 시작, 예약어 | 따옴표로 감싸 그대로 생성하고 DDL 위에 `-- ***스키마명 ... 필요!!` |
| Sort(속성순번)·DataType·Column 빈칸, Sort 가 숫자가 아님 | 그 컬럼만 빼고 생성, DDL 위 주석에 적음 |
| Sort 값 중복 | 같은 값끼리는 엑셀 행 순서 |
| Nullable 이 Y/N 이 아님 | NULL 허용으로 봄 |
| PK 인데 Nullable = Y, PK 가 real/double | 그대로 생성 |
| 같은 테이블명이 대소문자만 다르게 섞임, 테이블한글명이 행마다 다름 | 하나로 생성 |

**참고** — `int` → `integer` 표기 통일, decimal 의 Precision·Scale 이 둘 다 빈칸 → `decimal(38,18)`, Sort 가 연속되지 않음, Length/FK_YN 은 DDL 에 안 씀,
`time`/`timestamp with time zone`/`uuid` 는 Presto 버전 지원 확인, 복합 타입(`array(...)` 등)

## 옵션

| 컴포넌트 | 옵션 | 설명 |
|---|---|---|
| 검증 | (없음) | 설계 데이터만 연결. 스키마는 엑셀의 Schema 열을 씀 |
| DDL | 카탈로그 | 예) `iceberg_data`. 스키마는 엑셀의 Schema 열만 씀 |
| | 오류 있는 테이블은 제외 | 타입·이름이 **잘못된** 컬럼이 있을 때. 기본 켜짐. 끄면 그 컬럼만 빼고 생성하고 주석에 적음 |
| | base_dt 파티션 | 기본 켜짐. `partitioning = ARRAY['base_dt']` 추가 |
| | (옵션 없음) 시스템 컬럼 | 모든 테이블 **맨 앞에** `btch_id varchar, base_dt date, ld_dtm timestamp, src_sys_cd varchar` 를 항상 추가 |
| | (고급) Nullable = N 이면 NOT NULL | 기본 꺼짐. Presto Iceberg 의 NOT NULL 지원을 확인한 뒤 켜기 |
| | (고급) 컬럼 COMMENT 추가, IF NOT EXISTS, 파일 포맷, 추가 테이블 속성 | 속성 예) `format_version=2`. 여기에 `partitioning` 을 적으면 base_dt 파티션 대신 씀 |

## 결과 예

검증 결과는 `테이블명 - 컬럼 : 사유` 형식입니다. 테이블 전체에 해당하면 `테이블명 : 사유`, 엑셀 전체에 해당하면 사유만 적습니다.
행 번호와 입력값은 **문제 목록** 표에 있습니다.

```
❌ 테이블 2개 / 컬럼 6개 검증 · 오류 3 · 경고 1 · 참고 2 · 오류 있는 테이블 1개

[오류] 3건
- brz_order - tax_amt : decimal 정밀도 없음 → 컬럼 제외
- brz_cust - grade : 'smallint': Presto Iceberg 타입이 아님 → integer
- brz_cust : 정상 컬럼이 하나도 없음 (모든 컬럼이 오류이거나 빈칸) → 테이블 제외

[경고] 1건
- brz_order - reg_dtm : 표준 타입 아님: datetime → timestamp 로 변환

[참고] 2건
- Length 는 DDL 에 쓰지 않음 (Iceberg varchar 는 길이 없음)
- FK_YN 은 DDL 에 쓰지 않음 (Iceberg/Presto 는 FK 제약 미지원)
```

```sql
-- ===== DDL 을 만들지 않은 테이블 1개 =====
-- brz_cust : 만들 수 있는 컬럼이 없음 (grade: 'smallint': Presto Iceberg 타입이 아님 → integer)

-- tax_amt : decimal 정밀도 없음 (컬럼 제외)
CREATE TABLE IF NOT EXISTS iceberg_data.bronze.brz_order (
    btch_id varchar,
    base_dt date,
    ld_dtm timestamp,
    src_sys_cd varchar,
    order_id bigint,
    cust_nm varchar,
    order_amt decimal(18,2),
    reg_dtm timestamp
)
COMMENT 'PK : order_id'
WITH (
    format = 'PARQUET',
    partitioning = ARRAY['base_dt']
);
```

## 개발

```
bronzeddl/core.py                                검증 + DDL 로직 (표준 라이브러리)
bronzeddl/excel.py                               설계 엑셀 템플릿 읽기 (openpyxl)
langflow_component/bronze/*_template.py          컴포넌트 클래스 (개발용)
langflow_component/bronze/*Bronze_*.py           Langflow 에 붙여 넣는 파일 (자동 생성)
tools/build_bronze_component.py                  생성. 확인만: --check
tests/test_bronze.py                             python -m unittest tests.test_bronze -v
```

## 타입 변환표

엑셀 `DataType` → DDL 타입 (Presto Iceberg). 대소문자는 구분하지 않습니다.

| 엑셀 타입 | DDL 타입 | 표준 타입 | 비고 |
|---|---|---|---|
| `char` | `varchar` | ✔ | Iceberg 에 고정 길이 문자열이 없음. Length 는 안 씀 |
| `varchar` | `varchar` | ✔ | Length 는 안 씀 |
| `date` | `date` | ✔ | |
| `integer` | `integer` | ✔ | |
| `biginteger` | `bigint` | ✔ | |
| `decimal` | `decimal(p,s)` | ✔ | p 는 정수+소수 전체 자릿수 (최대 38). 둘 다 비면 `decimal(38,18)`, 하나만 비면 오류로 보고 그 컬럼을 뺌 |
| `binary` | `varbinary` | ✔ | Iceberg 의 binary 를 Presto 에서는 varbinary 로 적음 |
| `timestamp` | `timestamp` | ✔ | |
| `time` | `time` | ✔ | 엔진에 따라 미지원일 수 있음. 테스트 테이블로 먼저 확인 |
| `nvarchar` | `varchar` | | 경고. varchar 가 유니코드(UTF-8)를 그대로 저장 |
| `DATETIME` (`datetime2`, `smalldatetime` 포함) | `timestamp` | | 경고. 괄호가 있어도(`DATETIME(6)`) 같음 |
| `Duration` | `integer` | | 경고. 값이 정수인지, 단위(초/분/시간)가 무엇인지 확인 필요 |

- 이름이 바뀌는 표준 타입(`char`, `biginteger`, `binary`)은 검증 결과의 **참고** 에만 나옵니다 (CSV 에는 안 들어감).
- 표준이 아닌 `nvarchar`, `DATETIME`, `Duration` 은 DDL 은 만들어지고 **경고** 로 남아 CSV 에도 나옵니다.
