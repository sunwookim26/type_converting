# 원천 시스템별 DDL 변환 파일

원천 시스템마다 Langflow Custom Component 에 붙여 넣을 파일입니다. 파일은 모두 `langflow_component/` 폴더에 있습니다.

컴포넌트의 **원천 시스템 (스키마)** 에서 아래 `시스템` 코드를 고르면 `raw_iceberg.{시스템 소문자}.{테이블}` 로 만들어집니다.
예) BSCM 의 `TABLE_TEMP` → `raw_iceberg.bscm.table_temp` / LIMS 는 `LIMS 1.0` → `lims1`, `LIMS 2.0` → `lims2`

**고르는 기준은 DB 가 아니라 엑셀의 `Data Type` 칸에 적힌 타입 이름입니다.**
SAP·Maximo 처럼 솔루션 자체 타입(`CHAR`/`NUMC`, `ALN`/`UPPER` …)으로 적혀 있으면 솔루션 파일,
`VARCHAR2`, `nvarchar` 같은 DB 타입으로 적혀 있으면 DB 파일을 씁니다.

| No | 시스템 | 원천 DB | 솔루션 | 사용할 파일 | 비고 |
|---|---|---|---|---|---|
| 1 | EQUIS | Veeva Vault | Veeva | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | 메타가 Azure SQL(ADF 적재본) 기준 (`nvarchar`, `datetime` …). Vault 필드 타입(Text, Picklist …)으로 받으면 [`DDL_VeevaVault.py`](langflow_component/DDL_VeevaVault.py) |
| 2 | MDM | Oracle 11.2.0.4 | SAP MDG 7.0 SP05 | [`DDL_SAP_ABAP.py`](langflow_component/DDL_SAP_ABAP.py) | Data Type 이 Oracle 타입이면 [`DDL_Oracle_11_2_0_4.py`](langflow_component/DDL_Oracle_11_2_0_4.py) |
| 3 | LIMS 1.0 / LIMS 2.0 | MS-SQL 2017 | STARLIMS | [`DDL_MSSQL_2017.py`](langflow_component/DDL_MSSQL_2017.py) | 스키마: lims1 / lims2 (DB·솔루션이 다르면 알려주세요) |
| 4 | ERP | Oracle 10.2.0.5 | SAP ERP ECC 6.0 EhP4 | [`DDL_Oracle_10_2_0_5.py`](langflow_component/DDL_Oracle_10_2_0_5.py) | 메타가 Oracle 타입 (`VARCHAR2`, `NUMBER`, `CLOB`, `FLOAT`, `RAW`). ABAP 타입(`CHAR`, `DATS` …)으로 받으면 [`DDL_SAP_ABAP.py`](langflow_component/DDL_SAP_ABAP.py) |
| 5 | EAM | IBM DB2 11.1.0.0 | IBM Maximo | [`DDL_Maximo.py`](langflow_component/DDL_Maximo.py) | Data Type 이 Db2 타입이면 [`DDL_IBM_DB2.py`](langflow_component/DDL_IBM_DB2.py) |
| 6 | MES | MS-SQL 2012, 2019 | Syncade | [`DDL_MSSQL_2012.py`](langflow_component/DDL_MSSQL_2012.py) / [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | DB 인스턴스 버전에 맞춰 선택 (변환 규칙은 같음) |
| 7 | MX | MS-SQL 2019 Enterprise | Manufacturing Excellence | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | |
| 8 | SHE | Oracle 11.2.0.4 | Nexacro | [`DDL_Oracle_11_2_0_4.py`](langflow_component/DDL_Oracle_11_2_0_4.py) | Nexacro 는 화면 프레임워크 → DB 타입 기준 |
| 9 | SCP | MS-SQL 2019 Standard | In house | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | |
| 10 | CAMS | MS-SQL 2019 | IdentityIQ | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | |
| 11 | SRM | Oracle 12.2.0.1.0 | emro SMARTsuite 9.1 | [`DDL_Oracle_12_2_0_1.py`](langflow_component/DDL_Oracle_12_2_0_1.py) | |
| 12 | BCMS | MS-SQL 2019 | (없음) | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | |
| 13 | SFDC | Salesforce | Salesforce | [`DDL_Salesforce.py`](langflow_component/DDL_Salesforce.py) | 화면 표기(`Text`, `Lookup` …)·API 표기(`string`, `reference` …) 모두 인식 |
| 14 | BSCM | MS-SQL 2017 | AUD Platform | [`DDL_MSSQL_2017.py`](langflow_component/DDL_MSSQL_2017.py) | |
| 15 | CRMS | MS-SQL 2019 | (없음) | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | |
| 16 | LAS | MySQL 8.4 | Law.ai | [`DDL_MSSQL_2019.py`](langflow_component/DDL_MSSQL_2019.py) | 메타가 SQL Server 타입 (`datetime2`, `nvarchar`, `tinyint` …). MySQL 타입으로 받으면 [`DDL_MySQL_8_4.py`](langflow_component/DDL_MySQL_8_4.py) |

## 파일별로 묶으면

| 파일 | 시스템 |
|---|---|
| `DDL_VeevaVault.py` | (EQUIS 를 Vault 필드 타입으로 받을 때) |
| `DDL_SAP_ABAP.py` | MDM |
| `DDL_Maximo.py` | EAM |
| `DDL_Salesforce.py` | SFDC |
| `DDL_Oracle_11_2_0_4.py` | SHE |
| `DDL_Oracle_12_2_0_1.py` | SRM |
| `DDL_MSSQL_2017.py` | LIMS 1.0, LIMS 2.0, BSCM |
| `DDL_MSSQL_2012.py` | MES (2012 인스턴스) |
| `DDL_MSSQL_2019.py` | EQUIS (Azure SQL 메타), LAS (SQL Server 타입 메타), MES (2019 인스턴스), MX, SCP, CAMS, BCMS, CRMS |
| `DDL_Oracle_10_2_0_5.py` | ERP |
| `DDL_MySQL_8_4.py` | (LAS 를 MySQL 타입으로 받을 때) |

`DDL_IBM_DB2.py`(EAM), `DDL_Oracle_11_2_0_4.py`(MDM) 는
Maximo·SAP MDG 엑셀이 솔루션 타입이 아니라 DB 타입으로 작성된 경우에만 씁니다.

## 엑셀 Data Type 이 예상과 다를 때

변환 결과에서 `매핑 없는 타입` 경고가 많이 나오면 엑셀이 다른 기준(솔루션 타입 등)으로 작성됐을 가능성이 큽니다.
매핑 리포트의 `원천타입` 값 몇 개를 알려 주면 맞는 파일로 안내하거나 규칙을 추가합니다.
