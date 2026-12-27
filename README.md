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
