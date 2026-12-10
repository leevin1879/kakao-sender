"""이름 파싱 / 정규화 / JSON 추출 헬퍼."""
import json
import re


def extract_json_object(text):
    """문자열에서 JSON 객체/배열을 추출. 코드 펜스 / 일반 텍스트 둘 다 지원."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("AI 응답이 비어 있습니다")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.S)
    if fenced:
        return json.loads(fenced.group(1))

    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        return json.loads(text[start_obj:end_obj + 1])

    start_arr = text.find("[")
    end_arr = text.rfind("]")
    if start_arr != -1 and end_arr > start_arr:
        return json.loads(text[start_arr:end_arr + 1])

    raise ValueError("AI 응답에서 JSON을 찾을 수 없습니다")


def clean_name_text(text):
    """이름에서 불필요한 prefix/특수문자/노이즈 제거 + 길이/내용 검증."""
    name = str(text or "").strip()
    name = re.sub(r"^[\-•*\d\.\)\s]+", "", name).strip()
    name = re.sub(r"\s+", " ", name).strip()
    name = name.strip('"\',[]{}')
    if not name or len(name) > 40:
        return ""
    if not re.search(r"[A-Za-z가-힣]", name):
        return ""
    low = name.lower()
    blocked = [
        "json", "names", "schema", "image", "bbox", "text", "display",
        "search", "phone", "time", "button", "label", "name shown",
    ]
    if any(word in low for word in blocked):
        return ""
    return name


def extract_korean_display_name(text):
    """표시 이름은 검색 이름과 동일하게 처리, 최대 40자."""
    return clean_name_text(text)[:40]


def split_possible_name_lines(text):
    """줄바꿈 / 쉼표 / 세미콜론 / 파이프 등으로 여러 이름이 합쳐진 텍스트 분리."""
    raw = str(text or "")
    parts = re.split(r"[\n\r,、;;|]+", raw)
    result = []
    for part in parts:
        name = clean_name_text(part)
        if name:
            result.append(name)
    return result


def normalize_ai_names(parsed):
    """AI가 반환한 다양한 형식의 응답을 (display, search) 튜플 리스트로 정규화."""
    if isinstance(parsed, dict):
        if any(
            key in parsed
            for key in ("display", "display_name", "표시 이름", "search", "search_name", "검색 이름", "name")
        ):
            items = [parsed]
        else:
            items = parsed.get("names") or parsed.get("recipients") or parsed.get("data") or []
        if isinstance(items, dict):
            items = items.get("names") or items.get("items") or []
        if isinstance(items, str):
            items = split_possible_name_lines(items)
    else:
        items = parsed

    result = []
    seen = set()
    if not isinstance(items, list):
        return result

    for item in items:
        if isinstance(item, str):
            expanded = split_possible_name_lines(item)
            if len(expanded) > 1:
                for name in expanded:
                    key = (extract_korean_display_name(name), name)
                    if key not in seen:
                        seen.add(key)
                        result.append(key)
                continue
            search = clean_name_text(item)
            display = extract_korean_display_name(search)
        elif isinstance(item, dict):
            display = clean_name_text(
                item.get("display")
                or item.get("display_name")
                or item.get("표시 이름")
                or item.get("name")
                or ""
            )
            search = clean_name_text(
                item.get("search")
                or item.get("search_name")
                or item.get("검색 이름")
                or item.get("kakao")
                or display
            )
            if not search and display:
                search = display
            if display and ("\n" in display or "," in display or "、" in display):
                for name in split_possible_name_lines(display):
                    key = (extract_korean_display_name(name), name)
                    if key not in seen:
                        seen.add(key)
                        result.append(key)
                continue
            display = extract_korean_display_name(display or search)
        else:
            continue

        if not search:
            continue
        if not display:
            display = extract_korean_display_name(search)
        key = (display, search)
        if key in seen:
            continue
        seen.add(key)
        result.append((display, search))
    return result


def extract_names_from_text(text):
    """JSON이 깨진 응답에서도 라인 단위로 이름을 추출하는 폴백."""
    result = []
    seen = set()
    for raw in str(text or "").splitlines():
        line = raw.strip().strip('",[]{}')
        if not line:
            continue
        if ":" in line:
            line = line.split(":", 1)[1].strip().strip('",[]{}')
        line = clean_name_text(line)
        if not line:
            continue
        key = (extract_korean_display_name(line), line)
        if key not in seen:
            seen.add(key)
            result.append(key)
    return result[:100]
