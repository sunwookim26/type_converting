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

Bronze 설계 엑셀 템플릿을 그대로 읽어 Bronze 테이블의 DDL 을 `.sql` 파일로 저장합니다.

```
Custom Component (Bronze_ExcelReader)  →  Custom Component (Bronze_DDL)  →  Custom Component (DDL_SaveToSql)
```

| 순서 | 노드 | 붙여 넣을 파일 | 할 일 |
|---|---|---|---|
| 1 | Custom Component | [`Bronze_ExcelReader.py`](langflow_component/bronze/Bronze_ExcelReader.py) | **설계 엑셀 파일** 칸에 엑셀 올리기 (Read File 은 필요 없음) |
| 2 | Custom Component | [`Bronze_DDL.py`](langflow_component/bronze/Bronze_DDL.py) | **카탈로그** 입력 |
| 3 | Custom Component | [`DDL_SaveToSql.py`](langflow_component/DDL_SaveToSql.py) | 저장 폴더와 파일 이름 확인 |

**노드 연결**

| 앞 노드의 출력 | 뒤 노드의 입력 |
|---|---|
| `Bronze_ExcelReader` 의 **설계 데이터** | `Bronze_DDL` 의 **설계 데이터** |
| `Bronze_DDL` 의 **DDL** | `DDL_SaveToSql` 의 **저장할 텍스트** |

- 스키마는 테이블정의 시트의 주제영역(대)를 씁니다. 한글이 있으면 DDL 위에 `-- ***스키마명 영문 선언 필요!!` 가 들어갑니다.
- 컬럼 COMMENT 는 매핑정의 시트의 `원천테이블.원천칼럼` 입니다. 원천칼럼이 비어 있으면 `원천없음-{변환 설명}` 이 들어갑니다.
- 만들지 않은 테이블(스키마 없음 등)은 `.sql` 맨 위에, 값이 비어 뺀 컬럼(속성순번 없음 등)은 그 테이블의 DDL 위에 주석으로 적습니다.
- DDL 을 만들기 전에 검증만 먼저 하는 방법과 엑셀 시트 형식은 [bronze/README.md](langflow_component/bronze/README.md) 에 있습니다.
