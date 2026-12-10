"""서버(members-1879) 경유 AI 호출 — 이름 인식(OCR) / 메시지 생성 / 대화 요약.

예전에는 각 PC 가 직접 Ollama 서버(EC2)로 호출했다. 그런데:
  - 이름 인식(스크린샷에서 이름 읽기)은 비전(이미지) 모델이 필요한데, 그 서버는
    하드웨어 제약으로 작은 텍스트 전용 모델만 운영 중이라 이미지를 아예 못 받는다
    (HTTP 400 Bad Request. 2026-09-20 실제 서버로 확인).
  - 메시지 생성도 그 작은 모델(qwen3 0.6b/1.7b)로는 프롬프트를 무시하고 예시
    텍스트를 그대로 반환하는 문제가 확인됐다 (품질 미달).
그래서 desktop 앱이 직접 외부 AI 키를 갖지 않고(exe 디컴파일 유출 위험),
로그인 토큰(Bearer)으로 서버를 거쳐 Google Gemini 를 호출한다. 서버 쪽 구현은
members-1879 의 src/lib/kakao-sender-ai.ts + api/kakao-sender/ai 참고.
"""
from config import AI_SERVER_URL
from image_utils import prepare_ocr_image_b64
from network_dispatch import post_json_auth


def _call_ai_server(token, task, **fields):
    if not token:
        raise ValueError("로그인이 필요합니다")
    payload = {"task": task, **fields}
    result = post_json_auth(AI_SERVER_URL, payload, token, timeout=90)
    if not isinstance(result, dict) or not result.get("success"):
        message = (result or {}).get("message") if isinstance(result, dict) else None
        raise ValueError(message or "AI 서버 요청이 실패했습니다")
    return result.get("data") or {}


def ocr_names_from_image(image_path, token):
    """스크린샷에서 카카오톡 표시 이름을 읽어온다. [(display, search), ...] 반환.

    Gemini 는 한 장을 통째로 봐도 다수의 행을 정확히 구분하므로(작은 로컬 모델과 달리),
    예전처럼 행/청크로 잘라 여러 번 부르지 않고 고화질 1장으로 한 번에 요청한다.
    """
    image_b64 = prepare_ocr_image_b64(image_path, max_side=1600, quality=85)
    data = _call_ai_server(token, "ocr_names", image=image_b64, mimeType="image/jpeg")

    names = data.get("names") or []
    seen = set()
    out = []
    for item in names:
        if not isinstance(item, dict):
            continue
        display = str(item.get("display") or "").strip()
        search = str(item.get("search") or display).strip()
        if not display:
            display = search
        if not (display and search):
            continue
        key = (display, search)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)

    if not out:
        raise ValueError("AI가 이름을 찾지 못했습니다. 화면을 더 선명하게 캡처해보세요")
    return out


def generate_message(draft, token):
    """짧은 초안을 카카오톡으로 바로 보낼 수 있는 메시지로 다듬어 반환."""
    draft = str(draft or "").strip()
    if not draft:
        raise ValueError("메시지 초안을 입력해주세요")
    data = _call_ai_server(token, "generate_message", draft=draft)
    message = str(data.get("message") or "").strip()
    if not message:
        raise ValueError("AI 응답에서 메시지를 찾지 못했습니다")
    return message


def analyze_conversation(room, content, token):
    """카카오톡 대화 내용을 요약/할 일 정리 (대화 자동 수집 + AI 분석 탭에서 사용)."""
    content = str(content or "").strip()
    if not content:
        raise ValueError("분석할 대화 내용이 없습니다")
    data = _call_ai_server(token, "analyze_conversation", room=str(room or "대화방"), content=content)
    analysis = str(data.get("analysis") or "").strip()
    if not analysis:
        raise ValueError("AI 응답에서 분석 결과를 찾지 못했습니다")
    return analysis
