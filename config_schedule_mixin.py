"""첨부 파일 + 로그 + 설정 저장/불러오기 + 예약 발송 시간 관리."""
import json
import threading
from datetime import datetime

from tkinter import filedialog

from config import CONFIG_FILE, DEFAULT_AI_MODEL, DEFAULT_AI_URL
from file_utils import find_file_with_debug
from network_dispatch import load_network_dispatch_settings, save_network_dispatch_settings
from scheduler import (
    is_time_after_window_end,
    is_time_in_window,
    parse_hhmm,
    seoul_now,
)


class ConfigScheduleMixin:
    # ── 첨부 파일 ────────────────────────────────────
    def _add_files(self):
        ps = filedialog.askopenfilenames(
            title="첨부 파일 선택",
            filetypes=[
                ("사진 / 동영상", "*.png *.jpg *.jpeg *.gif *.mp4 *.avi *.mov *.webm"),
                ("모든 파일", "*.*"),
            ],
        )
        for p in ps:
            self.files_lb.insert("end", p)

    def _remove_file(self):
        sel = self.files_lb.curselection()
        if sel:
            self.files_lb.delete(sel[0])

    def _clear_files(self):
        self.files_lb.delete(0, "end")

    def _verify_files(self):
        """첨부 파일 경로가 실제로 존재하는지 확인 + 디버그 정보 출력."""
        files = list(self.files_lb.get(0, "end"))
        if not files:
            self.log("첨부 파일이 없습니다")
            return
        self.log("=" * 50)
        self.log(f"파일 경로 확인 ({len(files)}개)")
        for idx, f in enumerate(files, 1):
            ok, normalized, debug = find_file_with_debug(f)
            mark = "✓" if ok else "✗"
            self.log(f"[{idx}] {mark} 입력: {f}")
            self.log(f"    정규화: {normalized}")
            if not ok and debug:
                for line in debug.split("\n"):
                    self.log(f"    {line}")

    # ── 로그 ────────────────────────────────────────
    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"

        def _write():
            if not hasattr(self, "log_text"):
                self.pending_logs.append(line)
                return
            self.log_text.config(state="normal")
            self.log_text.insert("end", line)
            self.log_text.see("end")
            self.log_text.config(state="disabled")

        try:
            self.root.after(0, _write)
        except Exception:
            self.pending_logs.append(line)

    def _flush_pending_logs(self):
        if not hasattr(self, "log_text") or not self.pending_logs:
            return
        self.log_text.config(state="normal")
        for line in self.pending_logs:
            self.log_text.insert("end", line)
        self.pending_logs.clear()
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    # ── 설정 저장/불러오기 ──────────────────────────
    def _build_config(self):
        return {
            "config_version": 2,
            "kakao_path": self.kakao_path.get(),
            "recipients": [
                [self.tree.item(i, "values")[1], self.tree.item(i, "values")[2]]
                for i in self.tree.get_children()
            ],
            "phone_recipients": [
                [
                    self.phone_tree.item(i, "values")[1],
                    self.phone_tree.item(i, "values")[2],
                    self.phone_tree.item(i, "values")[3],
                ]
                for i in self.phone_tree.get_children()
            ],
            "recipient_groups": self.recipient_groups,
            "phone_recipient_groups": self.phone_recipient_groups,
            "message_templates": self.message_templates,
            "message": self.msg_text.get("1.0", "end-1c"),
            "message_area_height": self._get_msg_text_height(),
            "files": list(self.files_lb.get(0, "end")),
            "delay_min": self.delay_min.get(),
            "delay_max": self.delay_max.get(),
            "attach_wait": self.attach_wait.get(),
            "schedule_enabled": bool(self.schedule_enabled.get()),
            "schedule_start": self.schedule_start.get(),
            "schedule_end": self.schedule_end.get(),
            "batch_limit": self._get_batch_limit() if hasattr(self, "_get_batch_limit") else 0,
            "ai_url": self.ai_url.get(),
            "ai_model": self.ai_model.get(),
            "reader_rooms": self._reader_rooms_text(),
            "reader_folder": getattr(self, "reader_folder", None).get()
            if hasattr(self, "reader_folder") else "",
            "reader_hotkey": getattr(self, "reader_hotkey", None).get()
            if hasattr(self, "reader_hotkey") else "ctrl+s",
            "reader_auto_enabled": bool(self.reader_auto_enabled.get())
            if hasattr(self, "reader_auto_enabled") else False,
            "reader_auto_times": getattr(self, "reader_auto_times", None).get()
            if hasattr(self, "reader_auto_times") else "09:00",
        }

    def _reader_rooms_text(self):
        if hasattr(self, "reader_rooms"):
            try:
                return self.reader_rooms.get("1.0", "end-1c")
            except Exception:
                return ""
        return ""

    def _apply_config(self, cfg):
        if not isinstance(cfg, dict):
            return

        self.kakao_path.set(cfg.get("kakao_path", ""))
        groups = cfg.get("recipient_groups", {})
        if isinstance(groups, dict):
            self.recipient_groups = {
                str(name): rows
                for name, rows in groups.items()
                if isinstance(rows, list)
            }
            self._update_group_combo()

        phone_groups = cfg.get("phone_recipient_groups", {})
        if isinstance(phone_groups, dict):
            self.phone_recipient_groups = {
                str(name): rows
                for name, rows in phone_groups.items()
                if isinstance(rows, list)
            }
            self._update_phone_group_combo()

        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, r in enumerate(cfg.get("recipients", []), 1):
            if isinstance(r, (list, tuple)) and len(r) >= 2:
                self.tree.insert("", "end", values=(idx, str(r[0]), str(r[1])))
        self._refresh_count()

        for item in self.phone_tree.get_children():
            self.phone_tree.delete(item)
        next_idx = 1
        for r in cfg.get("phone_recipients", []):
            if not isinstance(r, (list, tuple)):
                continue
            if len(r) >= 3:
                display = str(r[0]).strip() or str(r[1]).strip()
                search = str(r[1]).strip() or display
                phone = str(r[2]).strip()
            elif len(r) == 2:
                display = str(r[0]).strip()
                search = display
                phone = str(r[1]).strip()
            else:
                continue
            if display and search and phone:
                self.phone_tree.insert("", "end", values=(next_idx, display, search, phone))
                next_idx += 1
        self._refresh_phone_count()

        templates = cfg.get("message_templates", {})
        if isinstance(templates, dict):
            self.message_templates = {
                str(topic): str(content)
                for topic, content in templates.items()
                if isinstance(content, str) and content.strip()
            }
            self._active_message_topic = None
            self._refresh_message_tabs()

        msg = cfg.get("message")
        if msg:
            self.msg_text.delete("1.0", "end")
            self.msg_text.insert("1.0", msg)
        self._set_msg_text_height(cfg.get("message_area_height", 150))

        self.files_lb.delete(0, "end")
        for f in cfg.get("files", []):
            self.files_lb.insert("end", f)

        self.delay_min.set(cfg.get("delay_min", 60))
        self.delay_max.set(cfg.get("delay_max", 300))
        self.attach_wait.set(cfg.get("attach_wait", 40))
        self.schedule_enabled.set(bool(cfg.get("schedule_enabled", False)))
        self.schedule_start.set(cfg.get("schedule_start", "09:00"))
        self.schedule_end.set(cfg.get("schedule_end", "21:00"))
        if hasattr(self, "batch_limit"):
            try:
                self.batch_limit.set(str(max(0, int(cfg.get("batch_limit", 0) or 0))))
            except Exception:
                self.batch_limit.set("0")
        self.ai_url.set(cfg.get("ai_url", DEFAULT_AI_URL))
        self.ai_model.set(cfg.get("ai_model", DEFAULT_AI_MODEL))

        if hasattr(self, "reader_rooms"):
            try:
                self.reader_rooms.delete("1.0", "end")
                self.reader_rooms.insert("1.0", cfg.get("reader_rooms", "") or "")
            except Exception:
                pass
        if hasattr(self, "reader_folder") and cfg.get("reader_folder"):
            self.reader_folder.set(cfg.get("reader_folder"))
        if hasattr(self, "reader_hotkey") and cfg.get("reader_hotkey"):
            self.reader_hotkey.set(cfg.get("reader_hotkey"))
        if hasattr(self, "reader_auto_enabled"):
            self.reader_auto_enabled.set(bool(cfg.get("reader_auto_enabled", False)))
        if hasattr(self, "reader_auto_times") and cfg.get("reader_auto_times"):
            self.reader_auto_times.set(cfg.get("reader_auto_times"))

    def _save_config(self, show_message=True):
        from tkinter import messagebox

        cfg = self._build_config()
        if cfg.get("schedule_enabled"):
            if not parse_hhmm(cfg.get("schedule_start")) or not parse_hhmm(cfg.get("schedule_end")):
                if show_message:
                    messagebox.showerror("오류", "예약 발송 시간은 HH:MM 형식으로 입력해주세요. 예: 09:00")
                return False

        try:
            CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

        token = self.token

        def _worker():
            try:
                result = save_network_dispatch_settings(token, cfg)
                if not result.get("success"):
                    raise RuntimeError(result.get("message") or "server save failed")
                self.log("설정 저장 완료: 서버(MySQL)")
                if show_message:
                    self.root.after(
                        0,
                        lambda: messagebox.showinfo(
                            "완료",
                            "설정이 계정에 저장되었습니다.\n다른 PC에서 로그인해도 같은 설정을 불러옵니다.",
                        ),
                    )
            except Exception as e:
                err_msg = str(e)
                self.log(f"서버 설정 저장 실패: {err_msg}")
                if show_message:
                    self.root.after(
                        0,
                        lambda: messagebox.showerror("오류", f"서버 설정 저장 실패:\n{err_msg}"),
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return True

    def _load_config(self):
        # 1. 로컬 캐시가 있으면 먼저 즉시 적용하여 UI 렌더링 지연(렉) 방지
        had_local = False
        if CONFIG_FILE.exists():
            try:
                local_cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                self._apply_config(local_cfg)
                had_local = True
            except Exception as e:
                self.log(f"로컬 캐시 설정 불러오기 실패: {e}")

        token = self.token

        # 2. 서버(RDS) 설정은 백그라운드 스레드에서 비동기로 가져와 UI에 반영
        def _worker():
            try:
                result = load_network_dispatch_settings(token)
                if result.get("success") and isinstance(result.get("data"), dict):
                    server_data = result["data"]
                    try:
                        CONFIG_FILE.write_text(
                            json.dumps(server_data, ensure_ascii=False), encoding="utf-8"
                        )
                    except Exception:
                        pass

                    def _apply_on_ui():
                        try:
                            self._apply_config(server_data)
                            self.log("설정 불러오기 완료: 서버(MySQL)")
                        except Exception as ui_err:
                            self.log(f"설정 적용 오류: {ui_err}")

                    self.root.after(0, _apply_on_ui)
                    return
            except Exception as e:
                self.log(f"서버 설정 불러오기 실패: {e}")

            if had_local:
                self.root.after(0, lambda: self._save_config(show_message=False))

        threading.Thread(target=_worker, daemon=True).start()

    # ── 예약 발송 시간 ───────────────────────────────
    def _schedule_is_enabled(self):
        try:
            return bool(self.schedule_enabled.get())
        except Exception:
            return False

    def _schedule_in_window(self):
        if not self._schedule_is_enabled():
            return True
        return is_time_in_window(seoul_now(), self.schedule_start.get(), self.schedule_end.get())

    def _schedule_after_end(self):
        if not self._schedule_is_enabled():
            return False
        return is_time_after_window_end(seoul_now(), self.schedule_start.get(), self.schedule_end.get())

    def _schedule_text(self):
        return f"{self.schedule_start.get()}~{self.schedule_end.get()} (서울)"

    def _start_schedule_monitor(self):
        def tick():
            try:
                if self._schedule_is_enabled():
                    now = seoul_now()
                    today_key = now.strftime("%Y-%m-%d")
                    valid = parse_hhmm(self.schedule_start.get()) and parse_hhmm(self.schedule_end.get())
                    if not valid:
                        self._set_status("예약 시간 형식 오류: HH:MM으로 입력해주세요", run_state=self.run_state)
                    elif self.run_state == "running" and self._schedule_after_end():
                        self.stop_flag = True
                        self.log("예약 종료 시간이 되어 현재 수신자 완료 후 중지합니다")
                        self._set_status(
                            f"예약 종료 시간 도달 - 현재 수신자 완료 후 중지 ({self._schedule_text()})",
                            run_state="stopping",
                            force_report=True,
                        )
                    elif (
                        self.start_btn["state"] != "disabled"
                        and self.run_state not in {"running", "stopping"}
                        and self._can_send_online()
                        and self._schedule_in_window()
                        and self.schedule_last_start_date != today_key
                    ):
                        self.schedule_last_start_date = today_key
                        self.log(f"예약 시작 시간이 되어 자동 발송을 시작합니다: {self._schedule_text()}")
                        self._start(scheduled=True)
            except Exception as e:
                self.log(f"예약 발송 체크 오류: {e}")
            finally:
                try:
                    self.root.after(30000, tick)
                except Exception:
                    pass

        self.root.after(5000, tick)
