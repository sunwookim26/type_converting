# type_converting

엑셀을 읽어 Iceberg DDL 을 만드는 Langflow 컴포넌트와 연결 방법입니다.

## 목차

1. [Raw Langflow](#1-raw-langflow)
2. [Bronze Langflow](#2-bronze-langflow)

---

## 1. Raw Langflow

원천 메타 엑셀을 읽어 RAW 테이블의 DDL 을 `.sql` 파일로 저장합니다.

```
Read File (엑셀)  →  Custom Component (DDL_*)  →  Custom Component (DDL_SaveToSql)
```

| 순서 | 노드 | 붙여 넣을 파일 | 할 일 |
|---|---|---|---|
| 1 | Read File | - | 원천 메타 엑셀 올리기 |
| 2 | Custom Component | [`raw`](langflow_component/raw) 폴더의 `DDL_*.py` 중 원천에 맞는 것 1개 | **카탈로그**와 **원천 시스템 코드 (스키마)** 입력. 비우면 오류가 나고 멈춤 |
| 3 | Custom Component | [`DDL_SaveToSql.py`](langflow_component/DDL_SaveToSql.py) | 저장 폴더와 파일 이름 확인 |

**노드 연결**

| 앞 노드의 출력 | 뒤 노드의 입력 |
|---|---|
| Read File 의 출력 | `DDL_*` 의 **원천 메타데이터** |
| `DDL_*` 의 **Iceberg DDL** | `DDL_SaveToSql` 의 **저장할 텍스트** |

- Custom Component 는 Code 창의 내용을 지우고 파일 내용을 통째로 붙여 넣은 뒤 저장합니다.
- 마지막 노드를 실행하면 Langflow 가 돌아가는 PC 의 `Downloads/langflow_ddl` 폴더에 저장됩니다.
- 어떤 `DDL_*.py` 를 쓸지, 엑셀 형식, 옵션, 오류 해결은 [raw/README.md](langflow_component/raw/README.md) 에 있습니다.

## 2. Bronze Langflow

Bronze 설계 엑셀 템플릿을 **원본 그대로** 읽어 Bronze 테이블의 DDL 을 `.sql` 파일로 저장합니다.

```
Custom Component (01_Bronze_ExcelReader)  →  Custom Component (02_Bronze_DDL)  →  Custom Component (DDL_SaveToSql)
```

| 순서 | 노드 | 붙여 넣을 파일 | 할 일 |
|---|---|---|---|
| 1 | Custom Component | [`01_Bronze_ExcelReader.py`](langflow_component/bronze/01_Bronze_ExcelReader.py) | **설계 엑셀 파일** 칸에 엑셀 올리기 (Read File 은 필요 없음) |
| 2 | Custom Component | [`02_Bronze_DDL.py`](langflow_component/bronze/02_Bronze_DDL.py) | **카탈로그** 입력 |
| 3 | Custom Component | [`DDL_SaveToSql.py`](langflow_component/DDL_SaveToSql.py) | 저장 폴더와 파일 이름 확인 |

**노드 연결**

| 앞 노드의 출력 | 뒤 노드의 입력 |
|---|---|
| `01_Bronze_ExcelReader` 의 **설계 데이터** | `02_Bronze_DDL` 의 **설계 데이터** |
| `02_Bronze_DDL` 의 **DDL** | `DDL_SaveToSql` 의 **저장할 텍스트** |

**제외 목록을 따로 뽑으려면 (선택)**

```
Custom Component (02_Bronze_DDL)  →  Custom Component (99_check_column_exception)  →  Custom Component (DDL_SaveToSql)
```

[`99_check_column_exception.py`](langflow_component/bronze/99_check_column_exception.py) 는 DDL 주석에서 빠진 컬럼과 테이블만 뽑아 `테이블명 - 컬럼명 : 이유` 텍스트로 정리합니다.
`DDL_SaveToSql` 을 하나 더 놓고 파일 이름을 `column_exception.txt` 로 바꾸면 파일로 저장됩니다.

**엑셀에서 읽는 시트** (1행 헤더, 2행부터 데이터)

| 시트 | 쓰는 곳 |
|---|---|
| 칼럼정의 | 테이블명(한글·영문), 컬럼명, 순서, 타입, 자릿수, PK |
| 테이블정의 | 주제영역(대) → 스키마 (아래 표) |
| 매핑정의 | 원천테이블, 원천칼럼, 변환 설명 → COMMENT |

시트는 이름으로 찾으므로 순서가 바뀌어도 됩니다. 필터로 숨긴 행도 모두 읽습니다.

**주제영역(대) → 스키마**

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

띄어쓰기까지 완전히 같아야 합니다. 표에 없는 값(`공통마스터`, `영업`, `qms` 등)은 오류로 보고 테이블을 만들지 않습니다.
주제영역을 추가하려면 `01_Bronze_ExcelReader.py` 위쪽의 `SUBJECT_SCHEMA` 에 한 줄을 넣습니다.

**결과 예**

```sql
-- ===== DDL 을 만들지 않은 테이블 3개 =====
-- pur_po : 스키마명 없음
-- loc_rltn : 맵핑된 스키마명 없음
-- itm_grp : 존재하지 않는 주제영역

-- rmk : 속성순번 없음 (컬럼 제외)
CREATE TABLE IF NOT EXISTS my_catalog.sld.ord_mst (
    btch_id varchar,
    base_dt date,
    ld_dtm timestamp,
    src_sys_cd varchar,
    ord_id bigint COMMENT 'TB_ORD.ORD_NO',
    load_dtm timestamp COMMENT '원천없음-적재 시각 입력'
)
COMMENT '주문 마스터 / PK : ord_id'
WITH (
    format = 'PARQUET',
    partitioning = ARRAY['base_dt']
);
```

| 경우 | 결과 |
|---|---|
| 주제영역(대)가 빈칸 | 테이블을 만들지 않고 맨 위에 `스키마명 없음` |
| 테이블정의 시트에 없는 테이블 | 테이블을 만들지 않고 맨 위에 `맵핑된 스키마명 없음` |
| 주제영역(대)가 위 8개에 없음 | 테이블을 만들지 않고 맨 위에 `존재하지 않는 주제영역`. 엑셀에 적힌 값은 `01_Bronze_ExcelReader` 의 **읽기 결과** 에 표시 |
| 속성순번, 데이터 타입, 칼럼명(영문)이 빈칸 | 그 컬럼만 빼고 DDL 위에 이유 표시. 속성순번은 `001` 처럼 적어도 됨 |
| decimal 인데 정밀도와 스케일이 **둘 다** 빈칸 | `decimal(38,18)` 로 만듦. 길이가 적혀 있어도 쓰지 않음 |
| decimal 인데 정밀도와 스케일 중 **하나만** 빈칸 | 그 컬럼만 빼고 DDL 위에 `decimal 정밀도 없음` 또는 `decimal 스케일 없음` 표시. 검증에서는 오류 |
| 타입이나 이름이 잘못됨 (예: `smallint`) | 테이블을 만들지 않고 맨 위에 이유 표시. `02_Bronze_DDL` 의 "오류 있는 테이블은 제외" 를 끄면 그 컬럼만 뺌 |
| 테이블명(한글), PK | 테이블 COMMENT 에 `한글명 / PK : 컬럼1, 컬럼2`. 한글명이 없으면 `PK : ...` 만, PK 가 없으면 `PK : 없음`, PK 컬럼이 빠졌으면 `key2(제외됨)` |
| 원천칼럼이 빈칸 | COMMENT 에 `원천없음-{변환 설명}` |
| 매핑정의 시트에 없는 컬럼 | COMMENT 없음. `01_Bronze_ExcelReader` 의 **읽기 결과** 에 이름 표시 |

- 시스템 컬럼 4개(`btch_id`, `base_dt`, `ld_dtm`, `src_sys_cd`)와 `base_dt` 파티션은 자동으로 들어갑니다.
- 표준 타입은 Presto Iceberg 타입으로 바꿉니다 (예: `biginteger` → `bigint`). `DATETIME` 은 `timestamp`, `nvarchar` 는 `varchar` 로 바꿉니다.
- 시트별 열 구성, 타입 변환표, DDL 을 만들기 전에 검증만 하는 방법은 [bronze/README.md](langflow_component/bronze/README.md) 에 있습니다.
