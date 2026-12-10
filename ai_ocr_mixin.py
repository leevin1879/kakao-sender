"""AI 이름 인식 (이미지 / 화면 캡처) + AI 메시지 생성.

실제 AI 호출은 서버(members-1879)가 로그인 토큰으로 인증해 대신 처리한다
(ai_ocr.py 참고) — 데스크톱 앱은 외부 AI 키를 갖지 않는다.
"""
import tempfile
import threading
import time
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox

import pyautogui

from ai_ocr import generate_message, ocr_names_from_image


class AIOCRMixin:
    # ── AI 이름 인식 ─────────────────────────────────
    def _ai_pick_image(self):
        if self.ai_busy:
            messagebox.showinfo("AI", "이미 AI 인식이 실행 중입니다")
            return
        p = filedialog.askopenfilename(
            title="이름 목록 이미지 선택",
            filetypes=[
                ("이미지", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("모든 파일", "*.*"),
            ],
        )
        if p:
            try:
                size_mb = Path(p).stat().st_size / (1024 * 1024)
                self.log(f"AI 이미지 파일 선택: {p} ({size_mb:.2f} MB)")
                if size_mb > 3:
                    messagebox.showinfo(
                        "AI 이미지 안내",
                        "이미지 파일이 커서 처리 시간이 길 수 있습니다.\n가능하면 '선택 영역 캡처'로 이름 부분만 선택하면 더 안정적입니다.",
                    )
            except Exception:
                pass
            self._start_ai_ocr(Path(p))

    def _ai_capture_screen(self):
        if self.ai_busy:
            messagebox.showinfo("AI", "이미 AI 인식이 실행 중입니다")
            return
        if not messagebox.askokcancel(
            "화면 캡처",
            "확인을 누르면 캡처 모드가 시작됩니다.\n마우스로 이름 목록 영역만 드래그하세요.",
        ):
            return

        self.ai_busy = True
        self._set_ai_loading(True, "영역 선택 중...")
        self.log("AI 영역 캡처 시작: 이름 목록 부분만 드래그하세요")
        self.root.iconify()
        threading.Thread(target=self._capture_then_ai_worker, daemon=True).start()

    def _capture_then_ai_worker(self):
        try:
            time.sleep(0.5)
            region = self._select_screen_region()
            if not region:
                raise ValueError("캡처 영역이 선택되지 않았습니다")
            img = pyautogui.screenshot(region=region)
            temp_path = Path(tempfile.gettempdir()) / f"kakao_sender_ai_{int(time.time())}.png"
            img.save(temp_path)
            self.root.after(0, self.root.deiconify)
            self.root.after(0, lambda: self.log(f"AI 영역 캡처 완료: {temp_path} / region={region}"))
            self._ai_ocr_worker(temp_path)
        except Exception as e:
            self.root.after(0, self.root.deiconify)
            self.root.after(0, lambda err=e: self._finish_ai_with_error(err))

    def _select_screen_region(self):
        done = threading.Event()
        result = {"region": None}

        def build_selector():
            overlay = tk.Toplevel()
            overlay.attributes("-fullscreen", True)
            overlay.attributes("-topmost", True)
            overlay.attributes("-alpha", 0.25)
            overlay.configure(bg="black")
            overlay.config(cursor="crosshair")

            canvas = tk.Canvas(overlay, bg="black", highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            start = {"x": 0, "y": 0}
            rect = {"id": None}

            def on_down(event):
                start["x"], start["y"] = event.x_root, event.y_root
                rect["id"] = canvas.create_rectangle(
                    event.x, event.y, event.x, event.y,
                    outline="red", width=3,
                )

            def on_move(event):
                if rect["id"] is not None:
                    canvas.coords(
                        rect["id"],
                        start["x"], start["y"],
                        event.x_root, event.y_root,
                    )

            def on_up(event):
                x1, y1 = start["x"], start["y"]
                x2, y2 = event.x_root, event.y_root
                left, top = min(x1, x2), min(y1, y2)
                width, height = abs(x2 - x1), abs(y2 - y1)
                if width > 20 and height > 20:
                    result["region"] = (left, top, width, height)
                overlay.destroy()
                done.set()

            def on_escape(_event=None):
                overlay.destroy()
                done.set()

            overlay.bind("<ButtonPress-1>", on_down)
            overlay.bind("<B1-Motion>", on_move)
            overlay.bind("<ButtonRelease-1>", on_up)
            overlay.bind("<Escape>", on_escape)
            overlay.focus_force()

        self.root.after(0, build_selector)
        done.wait()
        return result["region"]

    def _start_ai_ocr(self, image_path):
        self.ai_busy = True
        self._set_ai_loading(True, "AI 인식 중...")
        self.log(f"AI 이름 인식 시작: {image_path}")
        threading.Thread(target=self._ai_ocr_worker, args=(image_path,), daemon=True).start()

    def _ai_ocr_worker(self, image_path):
        try:
            recipients = ocr_names_from_image(image_path, self.token)
            self.root.after(0, lambda: self._apply_ai_recipients(recipients))
        except Exception as e:
            self.root.after(0, lambda err=e: self._finish_ai_with_error(err))

    def _apply_ai_recipients(self, recipients):
        self.ai_busy = False
        self._set_ai_loading(False, "완료")
        if not recipients:
            self.log("AI 이름 인식 결과 없음")
            messagebox.showwarning(
                "AI 결과 없음",
                "이미지에서 이름을 찾지 못했습니다.\n화면을 더 선명하게 캡처해보세요.",
            )
            return
        preview = ", ".join(f"{d}/{s}" for d, s in recipients[:10])
        if len(recipients) > 10:
            preview += f" ... 외 {len(recipients) - 10}명"
        self.log(f"AI 인식 목록: {preview}")
        added = self._insert_recipients(recipients)
        self.log(f"AI 이름 인식 완료: {len(recipients)}개 인식, {added}개 추가")
        messagebox.showinfo("AI 완료", f"{added}명이 수신자 목록에 추가되었습니다")

    def _finish_ai_with_error(self, error):
        self.ai_busy = False
        self._set_ai_loading(False, "실패")
        msg = str(error)
        self.log(f"AI 이름 인식 실패: {msg}")
        messagebox.showerror("AI 이름 인식 실패", msg)

    def _set_ai_loading(self, loading, status):
        self.ai_status.set(status)
        if loading:
            self.ai_progress.start(10)
        else:
            self.ai_progress.stop()

    def _test_ai_server(self):
        if self.ai_busy:
            messagebox.showinfo("AI", "이미 AI 인식이 실행 중입니다")
            return
        self.ai_busy = True
        self._set_ai_loading(True, "AI 테스트 중...")
        self.log("AI 서버 테스트 시작")
        threading.Thread(target=self._test_ai_server_worker, daemon=True).start()

    def _test_ai_server_worker(self):
        try:
            message = generate_message("안녕하세요, 테스트 메시지입니다", self.token)
            self.root.after(0, lambda: self._finish_ai_test(message))
        except Exception as e:
            self.root.after(0, lambda err=e: self._finish_ai_with_error(err))

    def _finish_ai_test(self, message):
        self.ai_busy = False
        self._set_ai_loading(False, "테스트 완료")
        self.log(f"AI 서버 테스트 완료: {message[:100]}")
        messagebox.showinfo("AI 테스트", f"AI 서버가 정상 응답했습니다.\n\n예시 응답: {message[:150]}")

    def _generate_ai_message(self):
        if self.ai_busy:
            messagebox.showinfo("AI", "이미 AI 작업이 실행 중입니다")
            return

        draft = self.msg_text.get("1.0", "end-1c").strip()
        if not draft:
            messagebox.showwarning("AI 메시지", "먼저 간단한 메시지 초안을 입력해주세요")
            return

        self.ai_busy = True
        self.msg_ai_status.set("AI 메시지 생성 중...")
        self._set_ai_loading(True, "메시지 생성 중...")
        self.log("AI 메시지 생성 시작")
        threading.Thread(target=self._generate_ai_message_worker, args=(draft,), daemon=True).start()

    def _generate_ai_message_worker(self, draft):
        try:
            message = generate_message(draft, self.token)
            self.root.after(0, lambda: self._apply_ai_message(message))
        except Exception as e:
            self.root.after(0, lambda err=e: self._finish_ai_message_with_error(err))

    def _apply_ai_message(self, message):
        self.ai_busy = False
        self._set_ai_loading(False, "완료")
        self.msg_ai_status.set("AI 메시지 생성 완료")
        self.msg_text.delete("1.0", "end")
        self.msg_text.insert("1.0", message)
        try:
            self._autosize_msg_text()
        except Exception:
            pass
        self.log(f"AI 메시지 생성 완료: {len(message)}자")
        messagebox.showinfo("AI 메시지", "메시지 내용이 AI로 생성되었습니다")

    def _finish_ai_message_with_error(self, error):
        self.ai_busy = False
        self._set_ai_loading(False, "실패")
        self.msg_ai_status.set("AI 메시지 생성 실패")
        msg = str(error)
        self.log(f"AI 메시지 생성 실패: {msg}")
        messagebox.showerror("AI 메시지 생성 실패", msg)
