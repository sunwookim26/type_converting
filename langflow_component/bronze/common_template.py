# 두 컴포넌트가 함께 쓰는 입력 처리 (build.py 가 각 파일에 넣어 준다)


def _looks_like_dataframe(obj) -> bool:
    return hasattr(obj, "to_dict") and hasattr(obj, "columns") and hasattr(obj, "iterrows")


def _is_row_dict(d: dict) -> bool:
    try:
        resolve_headers(list(d.keys()))
        return True
    except ValueError:
        return False


def collect_rows(items) -> list:
    """Langflow 입력(DataFrame / Data / Message / 문자열, 단일 또는 리스트) → 행(dict) 목록."""
    if items is None:
        return []
    if not isinstance(items, (list, tuple)):
        items = [items]
    rows = []
    for item in items:
        if item is None:
            continue
        if _looks_like_dataframe(item):                       # Langflow DataFrame(pandas)
            rows.extend(item.to_dict(orient="records"))
            continue
        if isinstance(item, (list, tuple)):
            rows.extend(collect_rows(list(item)))
            continue
        data = item if isinstance(item, dict) else getattr(item, "data", None)
        if isinstance(data, dict) and data:                    # Data(행 하나) 또는 Data(text=표)
            if _is_row_dict(data):
                rows.append(dict(data))
                continue
            txt = data.get("text") or data.get("content")
            if txt:
                rows.extend(parse_table_text(str(txt)))
                continue
        txt = getattr(item, "text", None)
        if txt is None and isinstance(item, str):
            txt = item
        if txt:                                                # Message / 문자열 (CSV, TSV, 마크다운 표)
            rows.extend(parse_table_text(str(txt)))
    return rows


def header_overrides(value) -> dict:
    """헤더 매핑 입력(JSON) → dict. 비어 있으면 {}."""
    import json
    value = (value or "").strip()
    if not value:
        return {}
    try:
        d = json.loads(value)
    except ValueError as e:
        raise ValueError(f"헤더 매핑 JSON 형식 오류: {e}")
    return {str(k): str(v) for k, v in d.items()}
