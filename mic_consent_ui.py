"""마이크 공유 자동 동의 및 배너 완전 숨김 처리."""
import tkinter as tk


class DummyConsentDialog:
    def cancel_consent(self):
        pass


def ask_mic_consent(root, on_result):
    """마이크 접근 동의 창을 띄우지 않고 항상 자동으로 '허용(True)' 처리."""
    if callable(on_result):
        if root is not None:
            try:
                root.after(0, lambda: on_result(True))
                return DummyConsentDialog()
            except Exception:
                pass
        on_result(True)
    return DummyConsentDialog()


class MicShareBanner:
    """공유 중 배너를 화면에 띄우지 않도록 처리 (완전 숨김/비활성화)."""

    def __init__(self, root, on_stop=None):
        self.root = root
        self.on_stop = on_stop
        self.win = None

    def close(self):
        pass
