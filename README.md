# type_converting

원천 시스템의 테이블/컬럼 메타데이터(엑셀)를 읽어서

1. **원천 기준 DDL** (MS SQL / Oracle / Db2 / MySQL 문법)
2. **Iceberg DDL** (watsonx.data Presto 기준, 옵션으로 Spark SQL)
3. **타입 매핑 리포트** (CSV, 확인이 필요한 컬럼 표시)

를 만드는 파이썬 도구입니다. 엑셀은 반출하지 않고, 이 코드만 가져가서 로컬에서 실행하는 방식입니다.

> ⚠️ 고객사 엑셀, 산출 DDL, 리포트는 이 저장소에 커밋하지 마세요. `.gitignore` 에 `*.xlsx`, `*.csv`, `out/` 이 막혀 있습니다.

## 요구 사항

- Python 3.8+
- `openpyxl` (엑셀 읽기용, CSV 만 쓸 거면 불필요)

```bash
pip install -r requirements.txt
```

## 사용법

```bash
# 지원 원천 목록
python -m ddlconv --list-sources

# MS SQL 메타 → Presto Iceberg DDL
python -m ddlconv -i source_meta.xlsx -s mssql --catalog iceberg_data --schema landing -o out

# Oracle, 특정 시트, 테이블 접두어, 테이블별 파일
python -m ddlconv -i meta.xlsx --sheet ORA -s oracle --schema landing --table-prefix ora_ --split -o out

# 옵션을 파일로 관리 (config.example.json 을 config.json 으로 복사해서 수정)
python -m ddlconv -c config.json
```

출력:

| 파일 | 내용 |
|---|---|
| `out/source_ddl.sql` | 엑셀 내용을 원천 DBMS 문법으로 재조립한 DDL (실제 원천 DDL 과 diff 용) |
| `out/iceberg_ddl.sql` | Presto(또는 Spark) Iceberg `CREATE TABLE` |
| `out/type_mapping_report.csv` | 컬럼별 원천 타입 → 중간 타입 → 타겟 타입, **확인사항** |

## 엑셀 형식

1행 헤더, 한 행 = 한 컬럼. 기본으로 아래 헤더를 자동 인식합니다(공백/대소문자/밑줄 무시).

| 논리 필드 | 인식하는 헤더 예 | 필수 |
|---|---|---|
| table | 테이블명, table_name | ✅ |
| column | 컬럼명, column_name | ✅ |
| type | 데이터타입, data_type | ✅ |
| precision | precision, 길이, length | |
| scale | scale, 소수점 | |
| pk | pk여부, pk, primary_key (Y/O/1/TRUE/√ 를 PK 로 인식) | |
| schema / nullable / comment | 스키마, null여부, 컬럼설명 | |

- 헤더 이름이 다르면 `config.json` 의 `"columns"` 에 지정합니다.
- 테이블명 셀이 비어 있으면(병합 셀) 윗 행 테이블명을 이어서 씁니다.
- 타입에 `varchar(100)`, `NUMBER(10,2)` 처럼 괄호가 붙어 있으면 precision/scale 컬럼보다 그걸 우선합니다.
- 문자형은 precision 을 **길이**로 해석합니다. `-1` 또는 `MAX` 는 `(MAX)` 로 봅니다.
- 날짜형 소수초는 precision ≤ 9 이면 precision, 그보다 크면(SQL Server `sys.columns` 의 datetime2 = 27,7) scale 을 씁니다.

## 지원 원천 (`--source`)

| 이름 | 대상 |
|---|---|
| `mssql` | MS SQL Server 2012~2019 (별칭 `sqlserver`) |
| `adf` | Azure Data Factory interim 타입 (Int32, String, DateTime …) |
| `oracle` | Oracle 10g/11g+ |
| `db2` | IBM Db2 LUW 11.x |
| `mysql` | MySQL / MariaDB |
| `sap_abap` | SAP ABAP Dictionary (CHAR, NUMC, DATS, CURR …) |
| `veeva` | Veeva Vault 필드 타입 |

ADF 에서 뽑은 메타라도 타입명이 `int`, `nvarchar` 같은 SQL Server 이름이면 `mssql` 을 쓰면 됩니다.

## 주요 변환 규칙 (Presto Iceberg)

- `tinyint`/`smallint` → `integer` (Iceberg 에 없음)
- 모든 문자형(`char`, `varchar(n)`, `nvarchar`, `clob` …) → `varchar` (Iceberg 문자열은 길이 제약 없음, `char` 뒤 공백은 원천 값 그대로 들어옴)
- `decimal` precision 38 초과 → 38 로 축소 + 경고, precision 없는 Oracle `NUMBER` → `decimal(38,10)` + 경고
- Oracle `DATE` → `timestamp` (시분초 포함), SQL Server `timestamp` → `varbinary` (rowversion)
- SAP `DATS`/`TIMS`/`NUMC` → `varchar` (00000000 같은 값, 앞자리 0 보존)
- PK 는 Iceberg/Presto 에서 제약이 없으므로 DDL 위에 주석으로만 남김
- `time`, `timestamp with time zone` 은 Presto 버전에 따라 Iceberg 지원이 달라서 리포트에 확인 경고. 미지원이면 `--time-as varchar`, `--tz-as timestamp`
- 이름은 기본 소문자, 예약어/특수문자는 `"..."` 로 감쌈. `--sanitize` 를 주면 특수문자를 `_` 로 치환

테이블 속성은 `--prop` 으로 추가합니다 (예: `--prop location=s3a://bucket/landing/tb_order`, `--prop "partitioning=ARRAY['reg_dt']"`).

## 매핑 추가/수정

`ddlconv/mappings/<원천>.py` 의 `RULES` 에 한 줄 추가하면 됩니다.

```python
"NEWTYPE": string(),                         # 문자열
"MYDEC":   decimal(default_p=18, default_s=2),
"FLAG":    simple(m.BOOLEAN, note="확인 메모"),
```

새 원천은 기존 파일을 복사해서 만들고 `mappings/__init__.py` 의 `_MODULES` 에 추가합니다.

## 테스트

```bash
python -m unittest discover -s tests -v
python tests/make_sample.py samples/sample.xlsx   # 가짜 샘플 엑셀 생성
```
