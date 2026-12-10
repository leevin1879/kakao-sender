"""시스템 트레이 아이콘 (닫기 → 트레이로 최소화 지원)."""
import sys
import threading
from pathlib import Path

import pystray
from PIL import Image


def _load_icon_image() -> Image.Image:
    """앱 아이콘을 로드. 번들/개발 모드 모두 지원."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", "."))
    else:
        base = Path(__file__).parent
    for name in ("icon.png", "icon.ico"):
        p = base / name
        if p.exists():
            try:
                return Image.open(p)
            except Exception:
                continue
    # 폴백: 16x16 단색 이미지
    return Image.new("RGBA", (16, 16), (37, 99, 235, 255))


class TrayIcon:
    """앱 백그라운드용 시스템 트레이 아이콘 래퍼.

    on_show: 트레이 'Show' 클릭 시 호출 (Tk 메인 스레드에서 root.deiconify 등 수행)
    on_quit: 트레이 'Quit' 클릭 시 호출 (Tk 메인 스레드에서 종료 처리)
    """

    def __init__(self, app_name: str, on_show, on_quit):
        self.app_name = app_name
        self.on_show = on_show
        self.on_quit = on_quit
        self._icon = None
        self._thread = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        image = _load_icon_image()
        menu = pystray.Menu(
            pystray.MenuItem("열기", self._handle_show, default=True),
            pystray.MenuItem("종료", self._handle_quit),
        )
        self._icon = pystray.Icon(
            "kakao_sender",
            icon=image,
            title=self.app_name,
            menu=menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._icon:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None

    def notify(self, message: str, title: str = None) -> None:
        if self._icon:
            try:
                self._icon.notify(message, title or self.app_name)
            except Exception:
                pass

    def _handle_show(self, icon, item):
        try:
            self.on_show()
        except Exception:
            pass

    def _handle_quit(self, icon, item):
        try:
            self.on_quit()
        except Exception:
            pass
