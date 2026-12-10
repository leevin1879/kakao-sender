"""파일 경로 정규화 / 클립보드 헬퍼."""
import os
import time
import unicodedata
from pathlib import Path

import pyperclip


def copy_clipboard(text):
    """텍스트를 클립보드에 복사 후 짧은 대기."""
    pyperclip.copy(text)
    time.sleep(0.2)


def normalize_path(p):
    """Windows 네이티브 형식(백슬래시)으로 경로 정규화. 한글 NFC 정규화도 적용."""
    # 한글 NFC 정규화 (macOS/Linux에서 복사된 경로 호환)
    p = unicodedata.normalize("NFC", str(p))
    # 백슬래시로 변환 + 절대경로
    return os.path.normpath(p)


def find_file_with_debug(file_path):
    """파일 존재 확인 + 디버그 정보 반환.

    Returns:
        (exists: bool, normalized_path: str, debug_info: str | None)
    """
    p = Path(normalize_path(file_path))
    if p.exists():
        return True, str(p), None

    # 부모 폴더에서 비슷한 파일 찾기
    parent = p.parent
    debug = []
    if not parent.exists():
        debug.append(f"부모 폴더 없음: {parent}")
        # 더 위 폴더 확인
        for ancestor in parent.parents:
            if ancestor.exists():
                debug.append(f"존재하는 상위 폴더: {ancestor}")
                try:
                    children = sorted([x.name for x in ancestor.iterdir()][:20])
                    debug.append("내부 항목: " + ", ".join(children))
                except Exception:
                    pass
                break
    else:
        debug.append(f"부모 폴더 존재: {parent}")
        try:
            files = sorted([x.name for x in parent.iterdir() if x.is_file()])[:20]
            debug.append(f"폴더 내 파일 (앞 {len(files)}개): " + ", ".join(files))
        except Exception as e:
            debug.append(f"폴더 읽기 실패: {e}")
    return False, str(p), "\n".join(debug)
