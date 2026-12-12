# type_converting

Langflow 커스텀 컴포넌트 **원천 → Iceberg DDL**.

엑셀(원천 시스템 테이블/컬럼 정의)을 Langflow 에서 파싱한 결과를 받아서

1. **원천 기준 DDL** (MS SQL / Oracle / Db2 / MySQL 문법)
2. **Apache Iceberg DDL** (watsonx.data Presto 기준, 옵션으로 Spark SQL)
3. **타입 매핑 리포트** (컬럼별 변환 결과와 확인사항)

을 출력합니다.

> ⚠️ 고객사 엑셀, 산출 DDL, 리포트는 이 저장소에 커밋하지 마세요. `.gitignore` 에 `*.xlsx`, `*.csv`, `out/` 이 막혀 있습니다.

## Langflow 에 넣는 방법

1. 이 저장소를 ZIP 으로 받아서 `langflow_component/SourceToIcebergDDL.py` 를 엽니다.
2. Langflow 에서 **Custom Component** 를 추가하고, Code 창에 파일 내용을 **통째로** 붙여 넣고 저장합니다.
3. 플로우 구성:

```
[File / 엑셀 파싱 컴포넌트] ──(DataFrame 권장)──▶ [원천 → Iceberg DDL]
                                                   ├─ 원천 DDL      (Message)
                                                   ├─ Iceberg DDL   (Message)
                                                   └─ 매핑 리포트    (DataFrame)
```

- 입력은 **DataFrame / Data / Message** 모두 받습니다. 엑셀 파싱 결과가 표 형태(DataFrame)면 가장 정확하고, 텍스트(CSV·TSV·마크다운 표)로 넘어와도 파싱합니다.
- 외부 패키지가 필요 없습니다 (표준 라이브러리만 사용).

### 컴포넌트 입력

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
