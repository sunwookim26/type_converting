# type_converting

> ## ⬇️ 이 파일 하나만 받으면 됩니다
> **[`langflow_component/SourceToIcebergDDL.py`](langflow_component/SourceToIcebergDDL.py)**
>
> Langflow 에서 Custom Component 를 추가하고, Code 창 내용을 지운 뒤 이 파일 내용을 통째로 붙여 넣고 저장하세요.
> 별도 설치는 필요 없습니다. 원천 DDL / Iceberg DDL 은 텍스트(Message)로 출력됩니다.

Langflow 커스텀 컴포넌트 **원천 → Iceberg DDL**.

엑셀(원천 시스템 테이블/컬럼 정의)을 Langflow 에서 파싱한 결과를 받아서

1. **원천 기준 DDL** (MS SQL / Oracle / Db2 / MySQL 문법)
2. **Apache Iceberg DDL** (watsonx.data Presto 기준, 옵션으로 Spark SQL)
3. **타입 매핑 리포트** (컬럼별 변환 결과와 확인사항)

을 출력합니다.

> ⚠️ 고객사 엑셀, 산출 DDL, 리포트는 이 저장소에 커밋하지 마세요. `.gitignore` 에 `*.xlsx`, `*.csv`, `out/` 이 막혀 있습니다.

## 사용 방법

### 1단계. 코드 받기

1. GitHub 저장소 화면에서 **Code → Download ZIP** 으로 받아 압축을 풉니다.
2. `langflow_component/SourceToIcebergDDL.py` 를 메모장/VS Code 로 엽니다.
   - 이 파일 하나만 있으면 됩니다. 별도 `pip install` 은 필요 없습니다 (표준 라이브러리만 사용).

### 2단계. Langflow 에 컴포넌트 등록

1. Langflow 에서 플로우를 열고, 왼쪽 컴포넌트 패널에서 **Custom Component**(또는 `+ New Custom Component`)를 캔버스에 추가합니다.
2. 추가된 노드의 **Code** 버튼(`</>`)을 눌러 코드 편집 창을 엽니다.
3. 기존 내용을 **전부 지우고** `SourceToIcebergDDL.py` 내용을 **통째로** 붙여 넣은 뒤 **Check & Save** 합니다.
4. 노드 이름이 **원천 → Iceberg DDL** 로 바뀌고 입력/출력 포트가 보이면 등록 완료입니다.

> 메뉴/버튼 위치는 Langflow 버전에 따라 조금 다를 수 있습니다.
> 저장 시 import 에러가 나면 에러 메시지와 Langflow 버전을 확인하세요 (아래 문제 해결 참고).

### 3단계. 플로우 연결

```
[엑셀 파싱 노드] ──▶ 원천 메타데이터 ┐
                                     │ [원천 → Iceberg DDL]
                                     ├─▶ 원천 DDL      (Message)  ──▶ Chat Output / 파일 저장 등
                                     ├─▶ Iceberg DDL   (Message)  ──▶ Chat Output / 파일 저장 등
                                     └─▶ 매핑 리포트    (DataFrame) ──▶ 표 확인 / CSV 저장 등
```

- 엑셀 파싱 노드의 출력은 **DataFrame(표)** 이 가장 정확합니다. **Data**(행 단위) 나 **Message**(CSV·TSV·마크다운 표 텍스트) 로 연결해도 됩니다.
- 시트가 여러 개면 원천별로 컴포넌트를 하나씩 두는 것을 권장합니다 (원천 종류가 시트마다 다를 수 있으므로).

### 4단계. 옵션 설정

필수는 **원천 종류** 하나이고, 나머지는 필요할 때만 채웁니다.

| 상황 | 설정 |
|---|---|
| MS SQL 원천 메타를 변환 | 원천 종류 = `mssql` |
| `iceberg_data.landing.테이블` 형태로 만들기 | 카탈로그 = `iceberg_data`, 스키마 = `landing` |
| 테이블명에 접두어 붙이기 | (고급) 테이블명 접두어 = `lz_mssql_` |
| 저장 위치 지정 | (고급) 추가 테이블 속성 = `location=s3a://버킷/landing` |
| Presto 가 time / timestamp with time zone 미지원 | (고급) TIME 처리 = `varchar`, 타임존 timestamp 처리 = `timestamp` |
| 엑셀 헤더가 `TBL_NM / COL_NM / DATA_TYPE` 처럼 다름 | (고급) 헤더 매핑(JSON) = `{"table": "TBL_NM", "column": "COL_NM", "type": "DATA_TYPE"}` |
| 일부 테이블만 | (고급) 대상 테이블 = `TB_ORDER, TB_CODE` |

### 5단계. 실행하고 결과 확인

플로우를 실행하면 노드 상태에 `테이블 N개 / 컬럼 N개 변환, 확인 필요 컬럼 N개` 가 표시됩니다.
**매핑 리포트의 `확인사항` 열이 비어 있지 않은 컬럼은 반드시 검토**하세요 (정밀도 손실, 미지원 타입 등).

예) 엑셀이 아래와 같고 원천 종류 `mssql`, 카탈로그 `iceberg_data`, 스키마 `landing` 이면

| 테이블명 | 컬럼명 | 데이터타입 | scale | precision | pk여부 |
|---|---|---|---|---|---|
| TB_ORDER | ORDER_ID | bigint | | | Y |
| | ORDER_NO | varchar | | 20 | Y |
| | AMT | decimal | 2 | 18 | |
| | ORDER_DT | datetime2 | | 7 | |

**원천 DDL**

```sql
CREATE TABLE TB_ORDER (
    ORDER_ID BIGINT NOT NULL,
    ORDER_NO VARCHAR(20) NOT NULL,
    AMT DECIMAL(18,2),
    ORDER_DT DATETIME2(7),
    CONSTRAINT PK_TB_ORDER PRIMARY KEY (ORDER_ID, ORDER_NO)
);
```

**Iceberg DDL (Presto)**

```sql
-- 원천 PK: order_id, order_no (Iceberg/Presto 는 PK 제약 미지원, 참고용)
CREATE TABLE IF NOT EXISTS iceberg_data.landing.tb_order (
    order_id bigint,
    order_no varchar,
    amt decimal(18,2),
    order_dt timestamp
)
WITH (
    format = 'PARQUET'
);
```

**매핑 리포트 (일부)**

| 컬럼명 | 원천타입 | 중간타입 | 타겟타입 | 확인사항 |
|---|---|---|---|---|
| ORDER_NO | varchar | STRING(20) | varchar | |
| AMT | decimal | DECIMAL(18,2) | decimal(18,2) | |
| ORDER_DT | datetime2 | TIMESTAMP | timestamp | 소수초 7자리 → Iceberg 는 마이크로초(6자리)까지 보존, 나머지 절삭 |

### 코드가 업데이트되면

1. GitHub 에서 ZIP 을 다시 받습니다.
2. 컴포넌트의 Code 창에 새 `SourceToIcebergDDL.py` 내용을 다시 통째로 붙여 넣고 저장합니다.
   (입력값은 대부분 유지되지만, 옵션이 추가/변경된 경우 다시 확인하세요)

### 문제 해결

| 증상 | 조치 |
|---|---|
| 저장 시 `No module named 'langflow.xxx'` | Langflow 버전에 따라 import 경로가 다릅니다. 에러 메시지와 버전을 알려주면 맞춰서 수정 |
| `필수 헤더를 못 찾음` | 엑셀 헤더 이름 확인 → 헤더 매핑(JSON) 으로 지정 |
| `메타데이터 행이 없습니다` | 엑셀 파싱 노드 출력이 비었는지, 연결한 출력 포트가 맞는지 확인 |
| 타입이 STRING 으로 나오고 `매핑 없는 타입` 경고 | 해당 원천의 매핑 규칙 추가 필요 (`ddlconv/core.py` 의 `*_RULES`) |
| 테이블이 하나로 합쳐지거나 쪼개짐 | 테이블명 열 확인 (빈 칸은 윗 행 테이블로 간주) |

### 컴포넌트 입력 전체

| 입력 | 설명 |
|---|---|
| 원천 메타데이터 | 엑셀 파싱 결과 |
| 원천 종류 | `mssql`, `oracle`, `db2`, `mysql`, `sap_abap`, `veeva`, `adf` |
| 카탈로그 / 스키마 | `CREATE TABLE 카탈로그.스키마.테이블` (비우면 생략) |
| (고급) 테이블명 접두어 | 예) `lz_ora_` |
| (고급) 타겟 엔진 | `presto`(기본) / `spark` |
| (고급) TIME 처리 / 타임존 timestamp 처리 | Presto 버전이 Iceberg time·timestamptz 를 지원하지 않으면 `varchar` / `timestamp` |
| (고급) 추가 테이블 속성 | 한 줄에 `key=value`. 예) `location=s3a://bucket/landing`, `partitioning=ARRAY['reg_dt']` |
| (고급) 헤더 매핑(JSON) | 헤더 이름이 기본과 다를 때. 예) `{"table": "TBL_NM", "column": "COL_NM", "type": "DATA_TYPE"}` |
| (고급) 대상 테이블 | 콤마 구분, 비우면 전체 |
| (고급) 이름 소문자 변환 / 이름 정리 / IF NOT EXISTS / COMMENT 에 원천 타입 | |

## 엑셀(메타데이터) 형식

1행 헤더, 한 행 = 한 컬럼. 아래 헤더는 자동 인식합니다(공백/대소문자/밑줄 무시).

| 필드 | 인식하는 헤더 예 | 필수 |
|---|---|---|
| 테이블 | 테이블명, table_name | ✅ |
| 컬럼 | 컬럼명, column_name | ✅ |
| 타입 | 데이터타입, data_type | ✅ |
| precision | precision, 길이, length | |
| scale | scale, 소수점 | |
| PK | pk여부, pk, primary_key (Y/O/1/TRUE/√ → PK) | |
| 스키마 / null 여부 / 설명 | 스키마, null여부, 컬럼설명 | |

- 테이블명 셀이 비어 있으면(병합 셀) 윗 행 테이블명을 이어서 씁니다.
- 타입에 `varchar(100)`, `NUMBER(10,2)` 처럼 괄호가 있으면 precision/scale 보다 우선합니다.
- 문자형은 precision 을 **길이**로 봅니다. `-1` / `MAX` 는 `(MAX)`.
- 날짜형 소수초: precision ≤ 9 이면 precision, 더 크면(SQL Server `sys.columns` 의 datetime2 = 27,7) scale.

## 주요 변환 규칙 (Presto Iceberg)

- `tinyint`/`smallint` → `integer` (Iceberg 에 없음)
- 모든 문자형 → `varchar` (Iceberg 문자열은 길이 제약 없음)
- `decimal` precision 38 초과 → 38 로 축소 + 경고, precision 없는 Oracle `NUMBER` → `decimal(38,10)` + 경고
- Oracle `DATE` → `timestamp`, SQL Server `timestamp`(rowversion) → `varbinary`
- SAP `DATS`/`TIMS`/`NUMC` → `varchar` (`00000000` 같은 값, 앞자리 0 보존)
- PK 는 Iceberg/Presto 제약이 없어서 DDL 위 주석으로만 남김
- 이름은 기본 소문자, 예약어/특수문자는 `"..."` 로 감쌈

## 구조 / 수정 방법

| 경로 | 내용 |
|---|---|
| `ddlconv/core.py` | 변환 로직 전체 (타입 매핑 규칙은 `*_RULES` 딕셔너리) |
| `langflow_component/component_template.py` | Langflow 컴포넌트 클래스 (입력/출력 정의) |
| `langflow_component/SourceToIcebergDDL.py` | **Langflow 에 붙여 넣는 파일** (자동 생성) |
| `tools/build_langflow_component.py` | 위 두 파일을 합쳐 붙여넣기용 파일 생성 |
| `ddlconv/__main__.py` | Langflow 없이 로컬에서 돌려보는 CLI |

매핑을 바꾼 뒤에는 붙여넣기용 파일을 다시 생성합니다.

```bash
python tools/build_langflow_component.py
python -m unittest discover -s tests -v
```

### 로컬 CLI (선택)

```bash
pip install openpyxl
python -m ddlconv -i meta.xlsx -s mssql --catalog iceberg_data --schema landing -o out
```
