"""발송 시작/중지 + 검색/활성화 테스트 + 이름/전화번호 발송 루프."""
import hashlib
import json
import random
import subprocess
import threading
import time
from pathlib import Path

from tkinter import messagebox, simpledialog

import pyautogui
pyautogui.FAILSAFE = False

from config import RESUME_FILE, STEP_S
from file_utils import copy_clipboard, find_file_with_debug, normalize_path
from kakao_window import (
    activate_kakao,
    find_kakao_window,
    open_kakao_search,
)
from scheduler import parse_hhmm


class SendStopped(Exception):
    """중지 버튼/원격 STOP 으로 발송 루프를 즉시 끊기 위한 예외."""


class SenderMixin:
    # ── 즉시 중지 지원 ───────────────────────────────
    # stop_flag 는 threading.Event 로 구현: True 로 바꾸는 순간 발송 스레드의 모든 대기(_sleep)가
    # 즉시 깨어나 SendStopped 를 던진다 → "현재 수신자 완료 후"가 아니라 바로 멈춘다.
    @property
    def stop_flag(self):
        event = getattr(self, "_stop_event", None)
        return bool(event is not None and event.is_set())

    @stop_flag.setter
    def stop_flag(self, value):
        event = getattr(self, "_stop_event", None)
        if event is None:
            event = threading.Event()
            self._stop_event = event
        if value:
            event.set()
        else:
            event.clear()

    def _sleep(self, seconds):
        """발송 루프 전용 대기. 중지 요청이 오면 즉시 SendStopped 를 던진다."""
        event = getattr(self, "_stop_event", None)
        if event is None:
            self.stop_flag = False
            event = self._stop_event
        if event.wait(max(0.0, float(seconds))):
            raise SendStopped()

    # ── 중지 위치 저장 / 이어서 보내기 ─────────────────
    def _recipients_key(self, mode=None):
        """현재 수신자 목록의 지문. 목록이 바뀌면 저장된 중지 위치는 무효."""
        mode = mode or self.last_send_mode
        try:
            items = self._get_phone_recipients() if mode == "phone" else self._get_recipients()
        except Exception:
            items = []
        raw = json.dumps([list(map(str, r)) for r in items], ensure_ascii=False)
        return f"{mode}:{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"

    def _read_resume_file_data(self):
        """RESUME_FILE 에서 전체 및 그룹별 중지 위치 데이터를 읽어 반환."""
        data = {"groups": {}}
        try:
            if RESUME_FILE.exists():
                loaded = json.loads(RESUME_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data.update(loaded)
        except Exception:
            pass
        groups = data.get("groups")
        if not isinstance(groups, dict):
            groups = {}
        # 구버전 단일 중지 데이터 호환 마이그레이션
        top_rkey = data.get("recipients_key")
        top_sent = int(data.get("sent", 0) or 0)
        top_total = int(data.get("total", 0) or 0)
        if top_rkey and top_total > 0 and 0 < top_sent < top_total and top_rkey not in groups:
            groups[top_rkey] = {
                "mode": "phone" if data.get("mode") == "phone" else "name",
                "sent": top_sent,
                "total": top_total,
                "run_state": data.get("run_state", "stopped"),
                "recipients_key": top_rkey,
                "saved_at": data.get("saved_at", time.time()),
            }
        data["groups"] = groups
        return data

    def _persist_progress(self):
        """sent/total/run_state 가 바뀔 때 그룹별로 파일에 저장 (다른 그룹을 발송해도 이전 그룹 중지 위치 유지)."""
        state = (self.last_send_mode, int(self.sent_count or 0), int(self.total_count or 0), self.run_state)
        if state == getattr(self, "_last_persisted_progress", None):
            return
        self._last_persisted_progress = state
        mode, sent, total, run_state = state
        rkey = self._recipients_key(mode)
        try:
            data = self._read_resume_file_data()
            groups = data.get("groups", {})
            if run_state == "completed" or total <= 0 or sent >= total:
                groups.pop(rkey, None)
                if data.get("recipients_key") == rkey:
                    data["sent"] = 0
                    data["total"] = 0
                    data["run_state"] = "completed"
                data["groups"] = groups
                if groups:
                    RESUME_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                elif RESUME_FILE.exists():
                    RESUME_FILE.unlink()
                if run_state == "completed" and hasattr(self, "resume_from_var"):
                    try:
                        self.root.after(0, lambda: self.resume_from_var.set(""))
                    except Exception:
                        pass
            else:
                entry = {
                    "mode": mode,
                    "sent": sent,
                    "total": total,
                    "run_state": run_state,
                    "recipients_key": rkey,
                    "saved_at": time.time(),
                }
                groups[rkey] = entry
                data.update(entry)
                data["groups"] = groups
                RESUME_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                if run_state in {"stopped", "error", "stopping"} and hasattr(self, "resume_from_var"):
                    next_num = str(sent + 1)
                    try:
                        self.root.after(0, lambda n=next_num: self.resume_from_var.set(n))
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            self.root.after(0, self._update_resume_button)
        except Exception:
            pass

    def _sync_group_resume_state(self, mode=None, log_restore=True):
        """현재 활성 탭/그룹의 수신자 목록에 맞춰 저장된 그룹별 중지 위치를 자동 복원하거나 초기화."""
        if getattr(self, "run_state", "idle") in {"running", "stopping", "shutting_down"}:
            return
        try:
            active_mode = mode or self._get_active_recipient_mode()
            rkey = self._recipients_key(active_mode)
            data = self._read_resume_file_data()
            entry = data.get("groups", {}).get(rkey)
            if entry:
                sent = int(entry.get("sent", 0) or 0)
                total = int(entry.get("total", 0) or 0)
            else:
                sent, total = 0, 0

            if total > 0 and 0 < sent < total:
                self.last_send_mode = active_mode
                self.sent_count, self.total_count, self.current_index = sent, total, sent
                self.run_state = "stopped"
                self.progress_status = (
                    f"중지된 위치 있음 ({sent}/{total}) - '이어서 보내기'를 누르면 {sent + 1}번째부터 계속"
                )
                self.progress_percent = sent / total * 100
                self._last_persisted_progress = (active_mode, sent, total, "stopped")
                self.status_var.set(self.progress_status)
                self.progress_var.set(self.progress_percent)
                if hasattr(self, "resume_from_var"):
                    self.resume_from_var.set(str(sent + 1))
                if log_restore and getattr(self, "_last_restored_group_key", None) != (rkey, sent, total):
                    self._last_restored_group_key = (rkey, sent, total)
                    mode_label = "전화번호" if active_mode == "phone" else "이름"
                    self.log(f"저장된 중지 위치 복원: {sent}/{total} ({mode_label} 발송, {sent + 1}번부터 이어서 가능)")
            else:
                if getattr(self, "run_state", "idle") in {"stopped", "error"}:
                    items = self._get_phone_recipients() if active_mode == "phone" else self._get_recipients()
                    self.sent_count = 0
                    self.total_count = len(items)
                    self.current_index = 0
                    self.run_state = "idle"
                    self.progress_status = "대기 중"
                    self.progress_percent = 0.0
                    self.status_var.set("대기 중")
                    self.progress_var.set(0)
                    if hasattr(self, "resume_from_var"):
                        self.resume_from_var.set("")
            self._update_resume_button()
        except Exception as e:
            self.log(f"중지 위치 확인 오류: {e}")

    def _load_resume_state(self):
        """앱 시작 시: 현재 목록 또는 다른 탭의 저장된 중지 위치 복원."""
        try:
            if not RESUME_FILE.exists():
                self._update_resume_button()
                return
            self._sync_group_resume_state(mode=self._get_active_recipient_mode(), log_restore=True)
            if not self._has_resume_point():
                data = self._read_resume_file_data()
                groups = data.get("groups", {})
                if groups:
                    self.log(
                        f"저장된 그룹별 중지 위치 {len(groups)}개가 있습니다 (해당 그룹을 불러오면 자동 복원되며, 시작 번호를 직접 입력해 이어 보낼 수도 있습니다)"
                    )
        except Exception as e:
            self.log(f"중지 위치 복원 실패: {e}")

    def _has_resume_point(self):
        sent, total = int(self.sent_count or 0), int(self.total_count or 0)
        return self.run_state in {"stopped", "error", "stopping"} and total > 0 and 0 < sent < total

    def _get_batch_limit(self):
        """1회 발송 인원 제한 값 반환 (0 이하 또는 빈 값은 전체 발송)."""
        try:
            raw = str(self.batch_limit.get() or "").strip() if hasattr(self, "batch_limit") else "0"
            return max(0, int(raw)) if raw else 0
        except Exception:
            return 0

    def _validate_batch_limit(self):
        """입력된 1회 발송 제한 값 유효성 검사. 유효하면 int 반환, 오류 시 None."""
        if not hasattr(self, "batch_limit"):
            return 0
        raw = str(self.batch_limit.get() or "").strip()
        if not raw:
            return 0
        try:
            val = int(raw)
            if val < 0:
                raise ValueError("negative")
            return val
        except ValueError:
            messagebox.showerror("오류", "1회 발송 제한은 0 이상의 숫자로 입력해주세요.")
            return None

    def _notify_batch_pause(self):
        """1회 발송 제한 도달 시 창을 앞으로 가져오고 알림을 울려 다음 회차 클릭을 안내."""
        if hasattr(self, "_show_window"):
            self._show_window()
        try:
            self.root.bell()
        except Exception:
            pass
        if hasattr(self, "_flash_taskbar"):
            self._flash_taskbar()

    def _update_resume_button(self):
        btn = getattr(self, "resume_btn", None)
        if btn is None:
            return
        try:
            can_send = self._can_send_online() and self.run_state not in {"running", "stopping", "shutting_down"}
            if self._has_resume_point():
                sent, total = int(self.sent_count or 0), int(self.total_count or 0)
                limit = self._get_batch_limit()
                if limit > 0:
                    next_start = sent + 1
                    next_end = min(total, sent + limit)
                    next_cnt = next_end - sent
                    label = f"다음 {next_cnt}명 보내기 ({next_start}~{next_end}/{total})"
                else:
                    label = f"이어서 보내기 ({sent + 1}/{total}번째부터)"
                btn.config(
                    state="normal" if can_send else "disabled",
                    text=label,
                )
                if hasattr(self, "resume_from_var") and not self.resume_from_var.get().strip():
                    self.resume_from_var.set(str(sent + 1))
            else:
                btn.config(
                    state="normal" if can_send else "disabled",
                    text="이어서 보내기",
                )
        except Exception:
            pass

    def _resume_send(self):
        """'이어서 보내기' 버튼: 입력한 시작 번호(N번째) 또는 저장된 중지 위치부터 발송 시작."""
        if self.run_state in {"running", "stopping"}:
            return
        raw_num = self.resume_from_var.get().strip() if hasattr(self, "resume_from_var") else ""
        active_mode = self._get_active_recipient_mode()
        if not raw_num and self._has_resume_point():
            active_mode = self.last_send_mode or active_mode

        recipients = self._get_phone_recipients() if active_mode == "phone" else self._get_recipients()
        total = len(recipients)
        if total <= 0:
            messagebox.showwarning(
                "이어서 보내기",
                "현재 탭에 수신자 목록이 없습니다.\n먼저 수신자 그룹을 불러오거나 수신자를 추가해주세요.",
            )
            return

        if raw_num:
            try:
                start_num = int(raw_num)
            except ValueError:
                messagebox.showerror("시작 번호 오류", f"시작 번호는 숫자로 입력해주세요 (1 ~ {total}).")
                if hasattr(self, "resume_from_entry"):
                    self.resume_from_entry.focus()
                return
            if not (1 <= start_num <= total):
                messagebox.showerror(
                    "시작 번호 오류",
                    f"시작 번호는 1번부터 {total}번 사이로 입력해주세요.\n(현재 수신자 총 {total}명)",
                )
                if hasattr(self, "resume_from_entry"):
                    self.resume_from_entry.focus()
                return
        elif self._has_resume_point() and 0 < int(self.sent_count or 0) < total:
            start_num = int(self.sent_count) + 1
        else:
            default_num = 1
            try:
                tree = self.phone_tree if active_mode == "phone" else self.tree
                sel = tree.selection()
                if sel:
                    vals = tree.item(sel[0], "values")
                    if vals:
                        default_num = max(1, min(int(vals[0]), total))
            except Exception:
                default_num = 1
            asked = simpledialog.askinteger(
                "이어서 보내기 (시작 번호 지정)",
                f"총 {total}명 중 몇 번째 수신자부터 발송을 시작할까요?\n(1 ~ {total} 사이 번호 입력)",
                initialvalue=default_num,
                minvalue=1,
                maxvalue=total,
                parent=self.root,
            )
            if asked is None:
                return
            start_num = int(asked)
            if hasattr(self, "resume_from_var"):
                self.resume_from_var.set(str(start_num))

        self.last_send_mode = active_mode
        self.sent_count = start_num - 1
        self.total_count = total
        self.current_index = start_num - 1
        self.phone_skip_current_on_resume = False
        mode_label = "전화번호" if active_mode == "phone" else "이름"
        self.log(f"이어서 보내기 지정: 총 {total}명 중 {start_num}번째 수신자부터 {mode_label} 발송을 시작합니다")
        self._resume_last_send()

    def _finish_immediate_stop(self, sent, total, mode_label=""):
        """즉시 중지 후 정리: 카카오톡 팝업 닫기 + 상태 보고."""
        self.log(f"즉시 중지되었습니다 ({sent}/{total}){mode_label}")
        try:
            self._cleanup_kakao_escape()
        except Exception:
            pass
        self._set_status(
            f"중지됨 ({sent}/{total})",
            sent / total * 100 if total else 0,
            run_state="stopped",
            current_index=sent,
            total_count=total,
            current_recipient="",
            sent_count=sent,
            force_report=True,
        )

    # ── 발송 시작 ────────────────────────────────────
    def _start(self, resume=False, scheduled=False, mode=None):
        send_mode = mode or self._get_active_recipient_mode()
        # 중지된 위치가 남아 있는데 '발송 시작'을 누르면 처음부터 다시 보낼지 확인
        if not resume and not scheduled and self._has_resume_point():
            sent, total = int(self.sent_count or 0), int(self.total_count or 0)
            if messagebox.askyesno(
                "이어서 보내기",
                f"중지된 위치가 있습니다 ({sent}/{total} 완료).\n\n"
                f"'예' = {sent + 1}번째부터 이어서 보내기\n"
                f"'아니오' = 처음부터 다시 보내기 (이미 받은 {sent}명이 다시 받습니다)",
            ):
                self._resume_last_send()
                return
        if send_mode == "phone":
            self._start_phone_send(resume=resume)
            return
        self.last_send_mode = "name"
        if not self._require_online_to_send():
            return
        if self._schedule_is_enabled():
            if not parse_hhmm(self.schedule_start.get()) or not parse_hhmm(self.schedule_end.get()):
                messagebox.showerror("오류", "예약 발송 시간은 HH:MM 형식으로 입력해주세요. 예: 09:00")
                return
            if not self._schedule_in_window():
                msg = f"현재는 예약 발송 가능 시간이 아닙니다.\n\n설정 시간: {self._schedule_text()}"
                if scheduled:
                    self.log(msg.replace("\n", " "))
                else:
                    messagebox.showwarning("예약 발송", msg)
                return
        if not self.kakao_path.get():
            messagebox.showerror("오류", "KakaoTalk.exe를 선택해주세요")
            return
        if not Path(self.kakao_path.get()).exists():
            messagebox.showerror("오류", "KakaoTalk.exe 파일을 찾을 수 없습니다")
            return

        recipients = self._get_recipients()
        if not recipients:
            messagebox.showerror("오류", "수신자를 한 명 이상 추가해주세요")
            return

        start_pos = 0
        if resume:
            start_pos = max(0, min(int(self.sent_count or 0), len(recipients)))
            if start_pos >= len(recipients):
                self._set_status(
                    f"이미 전체 완료 상태입니다 ({self.sent_count}/{len(recipients)})",
                    100,
                    run_state="completed",
                    total_count=len(recipients),
                    sent_count=len(recipients),
                    force_report=True,
                )
                return

        msg = self.msg_text.get("1.0", "end-1c").strip()
        if not msg:
            messagebox.showerror("오류", "메시지 내용을 입력해주세요")
            return
        if "{name}" not in msg:
            if not messagebox.askyesno(
                "확인",
                "메시지에 {name}이 없으므로 모든 수신자가 같은 내용을 받습니다.\n계속하시겠습니까?",
            ):
                return

        for f in self.files_lb.get(0, "end"):
            ok, normalized, debug = find_file_with_debug(f)
            if not ok:
                msg = f"파일을 찾을 수 없습니다:\n{f}\n\n정규화된 경로:\n{normalized}"
                if debug:
                    msg += f"\n\n디버그 정보:\n{debug}"
                messagebox.showerror("오류", msg)
                return

        batch_limit = self._validate_batch_limit()
        if batch_limit is None:
            return

        # 이미 실행 중이 아니면 카카오톡 실행
        if not find_kakao_window():
            try:
                subprocess.Popen([self.kakao_path.get()])
            except Exception as e:
                messagebox.showerror("KakaoTalk 실행 오류", str(e))
                return

        self.stop_flag = False
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._set_status(
            f"이어 보내기 준비 중... ({start_pos}/{len(recipients)} 완료)" if resume else "준비 중...",
            start_pos / len(recipients) * 100 if recipients else 0,
            run_state="running",
            current_index=start_pos,
            total_count=len(recipients),
            current_recipient="",
            sent_count=start_pos,
            force_report=True,
        )

        threading.Thread(
            target=self._run,
            args=(recipients, msg, list(self.files_lb.get(0, "end")), start_pos, batch_limit),
            daemon=True,
        ).start()

    def _start_phone_send(self, resume=False):
        self.last_send_mode = "phone"
        if not self._require_online_to_send():
            return
        if self._schedule_is_enabled():
            if not parse_hhmm(self.schedule_start.get()) or not parse_hhmm(self.schedule_end.get()):
                messagebox.showerror("오류", "예약 발송 시간은 HH:MM 형식으로 입력해주세요. 예: 09:00")
                return
            if not self._schedule_in_window():
                messagebox.showwarning(
                    "예약 발송",
                    f"현재는 예약 발송 가능 시간이 아닙니다.\n\n설정 시간: {self._schedule_text()}",
                )
                return
        if not self.kakao_path.get():
            messagebox.showerror("오류", "KakaoTalk.exe를 선택해주세요")
            return
        if not Path(self.kakao_path.get()).exists():
            messagebox.showerror("오류", "KakaoTalk.exe 파일을 찾을 수 없습니다")
            return

        recipients = self._get_phone_recipients()
        if not recipients:
            messagebox.showerror("오류", "전화번호 수신자를 한 명 이상 추가해주세요")
            return

        start_pos = 0
        if resume:
            start_pos = max(0, min(int(self.sent_count or 0), len(recipients)))
            if self.phone_skip_current_on_resume:
                skip_pos = max(start_pos, min(int(self.current_index or 0), len(recipients)))
                if skip_pos > start_pos:
                    self.log(
                        f"전화번호 다시 실행: 현재 수신자를 건너뛰고 {skip_pos + 1}번째부터 이어 보냅니다"
                        if skip_pos < len(recipients)
                        else "전화번호 다시 실행: 건너뛸 수신자가 마지막 항목입니다"
                    )
                    start_pos = skip_pos
                self.phone_skip_current_on_resume = False
            if start_pos >= len(recipients):
                self._set_status(
                    f"이미 전체 완료 상태입니다 ({self.sent_count}/{len(recipients)})",
                    100,
                    run_state="completed",
                    current_index=len(recipients),
                    total_count=len(recipients),
                    current_recipient="",
                    sent_count=len(recipients),
                    force_report=True,
                )
                return

        msg = self.msg_text.get("1.0", "end-1c").strip()
        if not msg:
            messagebox.showerror("오류", "메시지 내용을 입력해주세요")
            return
        if "{name}" not in msg:
            if not messagebox.askyesno(
                "확인",
                "메시지에 {name}이 없으므로 모든 수신자가 같은 내용을 받습니다.\n계속하시겠습니까?",
            ):
                return

        for f in self.files_lb.get(0, "end"):
            ok, normalized, debug = find_file_with_debug(f)
            if not ok:
                msg = f"파일을 찾을 수 없습니다:\n{f}\n\n정규화된 경로:\n{normalized}"
                if debug:
                    msg += f"\n\n디버그 정보:\n{debug}"
                messagebox.showerror("오류", msg)
                return

        batch_limit = self._validate_batch_limit()
        if batch_limit is None:
            return

        if not find_kakao_window():
            try:
                subprocess.Popen([self.kakao_path.get()])
            except Exception as e:
                messagebox.showerror("KakaoTalk 실행 오류", str(e))
                return

        self.stop_flag = False
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self._set_status(
            f"전화번호 이어 보내기 준비 중... ({start_pos}/{len(recipients)} 완료)"
            if resume
            else "전화번호 발송 준비 중...",
            start_pos / len(recipients) * 100 if recipients else 0,
            run_state="running",
            current_index=start_pos,
            total_count=len(recipients),
            current_recipient="",
            sent_count=start_pos,
            force_report=True,
        )

        threading.Thread(
            target=self._run_phone,
            args=(recipients, msg, list(self.files_lb.get(0, "end")), start_pos, batch_limit),
            daemon=True,
        ).start()

    def _stop(self):
        """중지 버튼: 대기/카운트다운 중이든 발송 동작 중이든 즉시 멈춘다."""
        self.stop_flag = True
        self.log("즉시 중지합니다...")
        self._set_status(
            "즉시 중지 중...",
            run_state="stopping",
            force_report=True,
        )

    def _test_search(self):
        """카카오톡에서 Ctrl+F로 검색창이 제대로 열리는지 테스트."""
        self.log("=" * 50)
        self.log("검색창 열기 테스트 시작...")

        def run_test():
            if not activate_kakao(timeout=10, verbose_log=self.log):
                self.log("✗ 카카오톡 활성화 실패. 먼저 '활성화 테스트' 실행")
                return

            hwnd = find_kakao_window()
            if not hwnd:
                self.log("✗ 카카오톡 창 핸들 없음")
                return

            self.log("3초 후 검색창을 엽니다... 카카오톡 창을 보세요")
            time.sleep(3)
            open_kakao_search(hwnd, self.log)
            time.sleep(2)
            self.log("→ 카카오톡에서 검색창이 열렸는지 확인하세요")
            self.log("  - 열렸다면: 발송 시작 가능")
            self.log("  - 안 열렸다면: 카카오톡 메인창을 직접 한 번 클릭한 후 다시 시도")

        threading.Thread(target=run_test, daemon=True).start()

    def _test_activate(self):
        """카카오톡 창 활성화 테스트 (디버그용)."""
        self.log("=" * 50)
        self.log("카카오톡 활성화 테스트 시작...")

        def run_test():
            # 카카오톡이 실행 중이지 않으면 시작
            if not find_kakao_window():
                self.log("카카오톡 창을 찾을 수 없습니다. KakaoTalk을 실행합니다...")
                kakao = self.kakao_path.get()
                if kakao and Path(kakao).exists():
                    try:
                        subprocess.Popen([kakao])
                        self.log(f"실행됨: {kakao}")
                        self.log("10초 대기 중...")
                        time.sleep(10)
                    except Exception as e:
                        self.log(f"오류: {e}")
                        return
                else:
                    self.log("KakaoTalk.exe 경로가 설정되지 않았거나 파일이 없습니다")
                    return

            ok = activate_kakao(timeout=15, verbose_log=self.log)
            if ok:
                self.log("✓ 테스트 성공: 카카오톡 창이 활성화되었습니다")
                self.log("이제 '발송 시작' 버튼을 누르세요")
            else:
                self.log("✗ 테스트 실패: 카카오톡 창 활성화 실패")
                self.log("해결 방법:")
                self.log("  1. 카카오톡이 로그인 되어 있는지 확인")
                self.log("  2. 시스템 트레이가 아닌 메인 창을 한 번 클릭해서 열기")
                self.log("  3. KakaoTalk.exe 경로가 정확한지 확인")

        threading.Thread(target=run_test, daemon=True).start()

    def _restart_kakao_for_next_phone_recipient(self, next_display, sent, total):
        self._set_status(
            f"[{sent}/{total} 완료] 다음 수신자를 위해 KakaoTalk 다시 준비 중...",
            sent / total * 100 if total else 0,
            run_state="running",
            total_count=total,
            current_recipient=next_display,
            sent_count=sent,
            force_report=True,
        )
        self.log(f"다음 수신자({next_display}) 발송 전 KakaoTalk를 다시 표시합니다")

        if not find_kakao_window():
            self.log("카카오톡 창이 보이지 않아 다시 실행을 시도합니다")
            try:
                subprocess.Popen([self.kakao_path.get()])
            except Exception as e:
                self.log(f"오류: KakaoTalk 실행 실패: {e}")
                self._set_status(
                    f"오류: KakaoTalk 실행 실패 ({e})",
                    run_state="error",
                    total_count=total,
                    current_recipient=next_display,
                    sent_count=sent,
                    force_report=True,
                )
                return False
            self.log("KakaoTalk 실행 후 10초 대기 중...")
            self._sleep(10)
        else:
            self._sleep(1)

        if not activate_kakao(verbose_log=self.log):
            self.log("오류: KakaoTalk 창을 다시 활성화할 수 없습니다")
            self._set_status(
                "오류: KakaoTalk 다시 표시 실패",
                run_state="error",
                total_count=total,
                current_recipient=next_display,
                sent_count=sent,
                force_report=True,
            )
            return False

        self.log("KakaoTalk 다시 표시 완료")
        return True

    # ── 이름 검색 발송 루프 ─────────────────────────
    def _run(self, recipients, msg_template, files, start_pos=0, batch_limit=0):
        sent = max(0, min(int(start_pos or 0), len(recipients)))
        total = len(recipients)
        batch_limit = max(0, int(batch_limit or 0))
        batch_end = min(total, sent + batch_limit) if batch_limit > 0 else total
        batch_sent = 0
        batch_reached = False
        try:
            self._set_status(
                "KakaoTalk 시작 대기 중...",
                sent / total * 100 if total else 0,
                run_state="running",
                current_index=sent,
                total_count=total,
                sent_count=sent,
                force_report=True,
            )
            # 이미 실행 중이면 짧게 대기, 아니면 10초 대기
            if find_kakao_window():
                self.log("카카오톡이 이미 실행 중입니다 (3초 대기)")
                self._sleep(3)
            else:
                self.log("KakaoTalk 시작 대기 중 (10초)...")
                self._sleep(10)

            if not activate_kakao(verbose_log=self.log):
                self.log("오류: KakaoTalk 창을 활성화할 수 없습니다")
                self.log("KakaoTalk이 실행 중이고 로그인되어 있는지 확인해주세요")
                self._set_status("오류: 카카오톡 활성화 실패", 0, run_state="error", force_report=True)
                return

            for idx, (display, find) in enumerate(recipients[start_pos:], start_pos + 1):
                if not self._wait_for_server_reconnect(sent, total, idx, display):
                    break
                if self.stop_flag:
                    self.log("중지되었습니다")
                    self._set_status(
                        f"중지됨 ({sent}/{total})",
                        run_state="stopped",
                        current_index=sent,
                        total_count=total,
                        current_recipient="",
                        sent_count=sent,
                        force_report=True,
                    )
                    break

                progress = (idx - 1) / total * 100
                self._set_status(f"[{idx}/{total}] {display} 발송 중...", progress, run_state="running", current_index=idx, total_count=total, current_recipient=display, sent_count=sent, force_report=True)
                self._highlight_recipient(idx)
                self.log(f"[{idx}/{total}] {display} 님에게 발송 중 (검색: {find})")
                personal = msg_template.replace("{name}", display)

                if not activate_kakao(verbose_log=self.log):
                    self.log("오류: KakaoTalk 창을 잃어버렸습니다. 중지합니다")
                    self._set_status(f"오류 발생 ({sent}/{total})", run_state="error", sent_count=sent, force_report=True)
                    break
                self._sleep(0.5)

                hwnd = find_kakao_window()
                if not hwnd:
                    self.log("오류: KakaoTalk 창 핸들을 찾을 수 없습니다")
                    self._set_status(f"오류 발생 ({sent}/{total})", run_state="error", sent_count=sent, force_report=True)
                    break

                # 검색창 열기 (창 클릭 + Ctrl+F)
                self._set_status(f"[{idx}/{total}] {display} - 검색 중...", progress, run_state="running", current_index=idx, total_count=total, current_recipient=display, sent_count=sent)
                open_kakao_search(hwnd, self.log)
                self._sleep(STEP_S)
                copy_clipboard(find)
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "v")
                self._sleep(STEP_S)
                pyautogui.press("enter")
                self._sleep(STEP_S)

                # 메시지 발송
                self._set_status(f"[{idx}/{total}] {display} - 메시지 발송 중...", progress, run_state="running", current_index=idx, total_count=total, current_recipient=display, sent_count=sent)
                copy_clipboard(personal)
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "v")
                self._sleep(STEP_S)
                pyautogui.press("enter")
                self._sleep(STEP_S)

                # 첨부 파일 발송
                if files:
                    self._set_status(
                        f"[{idx}/{total}] {display} - 첨부 파일 {len(files)}개 발송 중...",
                        progress,
                        run_state="running",
                        current_index=idx,
                        total_count=total,
                        current_recipient=display,
                        sent_count=sent,
                    )
                    pyautogui.hotkey("ctrl", "t")
                    self._sleep(STEP_S * 2)
                    files_str = " ".join(f'"{normalize_path(f)}"' for f in files)
                    copy_clipboard(files_str)
                    self._sleep(STEP_S)
                    pyautogui.hotkey("ctrl", "v")
                    self._sleep(STEP_S)
                    pyautogui.press("enter")
                    self._sleep(STEP_S)
                    pyautogui.press("enter")
                    self._sleep(STEP_S)
                    pyautogui.press("enter")

                    # 사용자 설정: 첨부 파일 업로드 대기 시간
                    try:
                        attach_wait_sec = max(1, int(self.attach_wait.get()))
                    except Exception:
                        attach_wait_sec = 40
                    # 카운트다운 표시
                    for remaining in range(attach_wait_sec, 0, -1):
                        self._set_status(
                            f"[{idx}/{total}] {display} - 첨부 파일 업로드 중... {remaining}초",
                            progress,
                            run_state="running",
                            current_index=idx,
                            total_count=total,
                            current_recipient=display,
                            sent_count=sent,
                        )
                        self._sleep(1)

                # 채팅 목록으로 돌아가기
                pyautogui.press("escape")
                self._sleep(STEP_S)
                pyautogui.press("escape")
                self._sleep(STEP_S)
                pyautogui.press("escape")
                self._sleep(STEP_S)
                pyautogui.press("escape")
                self._sleep(STEP_S)

                sent += 1
                batch_sent += 1
                done_progress = sent / total * 100
                self._set_status(
                    f"[{idx}/{total}] {display} ✓ 완료 ({sent}/{total})",
                    done_progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                    force_report=True,
                )
                self.log(f"  {display} 님에게 발송 완료 ({sent}/{total})")

                if batch_limit > 0 and sent >= batch_end and sent < total:
                    batch_reached = True
                    break

                if idx < total and not self.stop_flag:
                    dmin = max(1, self.delay_min.get())
                    dmax = max(dmin, self.delay_max.get())
                    delay = random.randint(dmin, dmax)
                    for remaining in range(delay, 0, -1):
                        if self.stop_flag:
                            break
                        if not self._wait_for_server_reconnect(sent, total, idx, display):
                            break
                        if self._schedule_after_end():
                            self.stop_flag = True
                            self.log("예약 종료 시간이 되어 다음 수신자 발송 전에 중지합니다")
                            break
                        self._set_status(
                            f"[{sent}/{total} 완료] 다음 수신자까지 {remaining}초 대기...",
                            done_progress,
                            run_state="running",
                            current_index=idx,
                            total_count=total,
                            current_recipient=display,
                            sent_count=sent,
                        )
                        self._sleep(1)

            if self.run_state == "error" and sent < total:
                self.log(f"중단: {sent}/{total} 명에게 발송됨")
            elif batch_reached and sent < total:
                next_start = sent + 1
                next_end = min(total, sent + batch_limit)
                next_cnt = next_end - sent
                self.log(
                    f"1회 발송 제한 도달: 이번 회차 {batch_sent}명 완료 (누적 {sent}/{total}, 다음 {next_start}~{next_end}번 대기)"
                )
                self._set_status(
                    f"이번 회차 완료 ({batch_sent}명 발송, 누적 {sent}/{total}) — '다음 {next_cnt}명 보내기'를 눌러 계속하세요",
                    sent / total * 100 if total else 0,
                    run_state="stopped",
                    current_index=sent,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
                self.root.after(0, self._notify_batch_pause)
            elif self.stop_flag:
                self._set_status(
                    f"중지됨 ({sent}/{total})",
                    run_state="stopped",
                    current_index=sent,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
            elif sent >= total:
                self._set_status(f"🎉 전체 완료! {sent}/{total} 명에게 발송됨", 100, run_state="completed", current_index=total, total_count=total, current_recipient="", sent_count=sent, force_report=True)
                self.root.after(0, self._notify_completion)
                self.log(f"완료: {sent}/{total} 명에게 발송됨")
            else:
                self._set_status(
                    f"중단됨 ({sent}/{total}) - 남은 수신자가 있습니다",
                    sent / total * 100 if total else 0,
                    run_state="error",
                    current_index=sent,
                    total_count=total,
                    sent_count=sent,
                    force_report=True,
                )
                self.log(f"중단: {sent}/{total} 명에게 발송됨")
        except SendStopped:
            self._finish_immediate_stop(sent, total)
        except Exception as e:
            self.log(f"오류: {e}")
            self._set_status(f"오류: {e}", run_state="error", sent_count=sent, force_report=True)
        finally:
            self.root.after(0, lambda: self.start_btn.config(state="normal" if self._can_send_online() else "disabled"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
            self.root.after(0, self._update_resume_button)

    # ── 전화번호 발송 루프 ──────────────────────────
    def _run_phone(self, recipients, msg_template, files, start_pos=0, batch_limit=0):
        sent = max(0, min(int(start_pos or 0), len(recipients)))
        start_pos = sent
        total = len(recipients)
        skipped = 0
        batch_limit = max(0, int(batch_limit or 0))
        batch_end = min(total, sent + batch_limit) if batch_limit > 0 else total
        batch_sent = 0
        batch_reached = False

        def skip_current_recipient(idx, display, reason):
            nonlocal sent, skipped
            skipped += 1
            sent = max(sent, idx)
            progress = sent / total * 100 if total else 0
            self.log(f"  {display} 전화번호 발송 건너뜀: {reason}")
            self._cleanup_kakao_escape()
            self._set_status(
                f"[{idx}/{total}] {display} 건너뜀 - 다음 수신자로 이동 ({sent}/{total})",
                progress,
                run_state="running",
                current_index=sent,
                total_count=total,
                current_recipient="",
                sent_count=sent,
                force_report=True,
            )

        try:
            self._set_status(
                "KakaoTalk 시작 대기 중...",
                sent / total * 100 if total else 0,
                run_state="running",
                current_index=sent,
                total_count=total,
                sent_count=sent,
                force_report=True,
            )
            if find_kakao_window():
                self.log("카카오톡이 이미 실행 중입니다 (3초 대기)")
                self._sleep(3)
            else:
                self.log("KakaoTalk 시작 대기 중 (10초)...")
                self._sleep(10)

            if not activate_kakao(verbose_log=self.log):
                self.log("오류: KakaoTalk 창을 활성화할 수 없습니다")
                self._set_status("오류: 카카오톡 활성화 실패", 0, run_state="error", force_report=True)
                return

            for idx, (display, search, phone) in enumerate(recipients[start_pos:], start_pos + 1):
                if batch_limit > 0 and idx > batch_end:
                    batch_reached = True
                    break
                if not self._wait_for_server_reconnect(sent, total, idx, display):
                    break
                if self.stop_flag:
                    self.log("중지되었습니다")
                    self._set_status(
                        f"중지됨 ({sent}/{total})",
                        run_state="stopped",
                        current_index=sent,
                        total_count=total,
                        current_recipient="",
                        sent_count=sent,
                        force_report=True,
                    )
                    break

                progress = (idx - 1) / total * 100
                self._set_status(
                    f"[{idx}/{total}] {display} 전화번호 발송 중...",
                    progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                    force_report=True,
                )
                self._highlight_phone_recipient(idx)
                self.log(f"[{idx}/{total}] {display} 님에게 발송 중 (검색: {search}, 전화번호: {phone})")
                personal = msg_template.replace("{name}", display)

                if not activate_kakao(verbose_log=self.log):
                    skip_current_recipient(idx, display, "KakaoTalk 창 활성화 실패")
                    continue
                self._sleep(0.5)

                hwnd = find_kakao_window()
                if not hwnd:
                    skip_current_recipient(idx, display, "KakaoTalk 창 핸들 없음")
                    continue

                self._set_status(
                    f"[{idx}/{total}] {display} - 이름 검색 중...",
                    progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                )
                open_kakao_search(hwnd, self.log)
                self._sleep(STEP_S)
                copy_clipboard(search)
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "a")
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "v")
                self._sleep(STEP_S)

                self._set_status(
                    f"[{idx}/{total}] {display} - 전화번호 입력 중...",
                    progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                )
                for _ in range(3):
                    pyautogui.press("tab")
                    self._sleep(0.2)
                copy_clipboard(phone)
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "v")
                self._sleep(STEP_S)
                pyautogui.press("enter")
                self._sleep(STEP_S)
                pyautogui.press("enter")
                self._sleep(STEP_S)

                self._set_status(
                    f"[{idx}/{total}] {display} - 메시지 발송 중...",
                    progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                )
                copy_clipboard(personal)
                self._sleep(STEP_S)
                pyautogui.hotkey("ctrl", "v")
                self._sleep(STEP_S)
                pyautogui.press("enter")
                self._sleep(STEP_S)

                if files:
                    self._set_status(
                        f"[{idx}/{total}] {display} - 첨부 파일 {len(files)}개 발송 중...",
                        progress,
                        run_state="running",
                        current_index=idx,
                        total_count=total,
                        current_recipient=display,
                        sent_count=sent,
                    )
                    pyautogui.hotkey("ctrl", "t")
                    self._sleep(STEP_S * 2)
                    files_str = " ".join(f'"{normalize_path(f)}"' for f in files)
                    copy_clipboard(files_str)
                    self._sleep(STEP_S)
                    pyautogui.hotkey("ctrl", "v")
                    self._sleep(STEP_S)
                    pyautogui.press("enter")
                    self._sleep(STEP_S)
                    pyautogui.press("enter")

                    try:
                        attach_wait_sec = max(1, int(self.attach_wait.get()))
                    except Exception:
                        attach_wait_sec = 40
                    for remaining in range(attach_wait_sec, 0, -1):
                        self._set_status(
                            f"[{idx}/{total}] {display} - 첨부 파일 업로드 중... {remaining}초",
                            progress,
                            run_state="running",
                            current_index=idx,
                            total_count=total,
                            current_recipient=display,
                            sent_count=sent,
                        )
                        self._sleep(1)

                pyautogui.press("escape")
                self._sleep(STEP_S)

                sent += 1
                batch_sent += 1
                done_progress = sent / total * 100
                self._set_status(
                    f"[{idx}/{total}] {display} 완료 ({sent}/{total})",
                    done_progress,
                    run_state="running",
                    current_index=idx,
                    total_count=total,
                    current_recipient=display,
                    sent_count=sent,
                    force_report=True,
                )
                self.log(f"  {display} 님에게 전화번호 발송 완료 ({sent}/{total})")

                if batch_limit > 0 and sent >= batch_end and sent < total:
                    batch_reached = True
                    break

                if idx < total and not self.stop_flag:
                    next_display = recipients[idx][0]
                    if not self._wait_for_server_reconnect(sent, total, idx + 1, next_display):
                        break
                    if not self._restart_kakao_for_next_phone_recipient(next_display, sent, total):
                        self.log("KakaoTalk 재준비 실패: 팝업을 닫고 다음 수신자로 계속합니다")
                        self._cleanup_kakao_escape()
                        self._set_status(
                            f"[{sent}/{total} 완료] KakaoTalk 정리 후 다음 수신자로 이동",
                            done_progress,
                            run_state="running",
                            current_index=sent,
                            total_count=total,
                            current_recipient="",
                            sent_count=sent,
                            force_report=True,
                        )
                        continue
                    dmin = max(1, self.delay_min.get())
                    dmax = max(dmin, self.delay_max.get())
                    delay = random.randint(dmin, dmax)
                    for remaining in range(delay, 0, -1):
                        if self.stop_flag:
                            break
                        if not self._wait_for_server_reconnect(sent, total, idx, display):
                            break
                        if self._schedule_after_end():
                            self.stop_flag = True
                            self.log("예약 종료 시간이 되어 다음 수신자 발송 전에 중지합니다")
                            break
                        self._set_status(
                            f"[{sent}/{total} 완료] 다음 수신자까지 {remaining}초 대기...",
                            done_progress,
                            run_state="running",
                            current_index=idx,
                            total_count=total,
                            current_recipient=display,
                            sent_count=sent,
                        )
                        self._sleep(1)

            if self.run_state == "error" and sent < total:
                self.log(f"중단: {sent}/{total} 명에게 전화번호 발송됨")
            elif batch_reached and sent < total:
                next_start = sent + 1
                next_end = min(total, sent + batch_limit)
                next_cnt = next_end - sent
                self.log(
                    f"1회 발송 제한 도달: 이번 회차 {batch_sent}명 완료 (누적 {sent}/{total}, 다음 {next_start}~{next_end}번 대기)"
                )
                self._set_status(
                    f"이번 회차 완료 ({batch_sent}명 발송, 누적 {sent}/{total}) — '다음 {next_cnt}명 보내기'를 눌러 계속하세요",
                    sent / total * 100 if total else 0,
                    run_state="stopped",
                    current_index=sent,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
                self.root.after(0, self._notify_batch_pause)
            elif self.stop_flag:
                self._set_status(
                    f"중지됨 ({sent}/{total})",
                    run_state="stopped",
                    current_index=sent,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
            elif sent >= total:
                done_text = (
                    f"전체 완료! {sent - skipped}/{total} 명에게 발송됨, {skipped}명 건너뜀"
                    if skipped
                    else f"전체 완료! {sent}/{total} 명에게 발송됨"
                )
                self._set_status(
                    done_text,
                    100,
                    run_state="completed",
                    current_index=total,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
                self.root.after(0, self._notify_completion)
                if skipped:
                    self.log(f"완료: {sent - skipped}/{total} 명에게 전화번호 발송됨, {skipped}명 건너뜀")
                else:
                    self.log(f"완료: {sent}/{total} 명에게 전화번호 발송됨")
            else:
                self._set_status(
                    f"중단됨 ({sent}/{total}) - 남은 전화번호 수신자가 있습니다",
                    sent / total * 100 if total else 0,
                    run_state="error",
                    current_index=sent,
                    total_count=total,
                    sent_count=sent,
                    force_report=True,
                )
                self.log(f"중단: {sent}/{total} 명에게 전화번호 발송됨")
        except SendStopped:
            self._finish_immediate_stop(sent, total, " - 전화번호 발송")
        except Exception as e:
            if "idx" in locals() and "display" in locals() and not self.stop_flag and self._can_send_online():
                sent = max(sent, int(idx or 0))
                self.log(f"전화번호 발송 오류로 현재 수신자를 건너뜁니다: {display} ({e})")
                self._cleanup_kakao_escape()
                self._set_status(
                    f"[{sent}/{total}] {display} 오류 - 다음 수신자로 이동 ({sent}/{total})",
                    sent / total * 100 if total else 0,
                    run_state="running",
                    current_index=sent,
                    total_count=total,
                    current_recipient="",
                    sent_count=sent,
                    force_report=True,
                )
                if sent < total:
                    if batch_limit > 0 and sent >= batch_end:
                        next_start = sent + 1
                        next_end = min(total, sent + batch_limit)
                        next_cnt = next_end - sent
                        self._set_status(
                            f"이번 회차 완료 (누적 {sent}/{total}) — '다음 {next_cnt}명 보내기'를 눌러 계속하세요",
                            sent / total * 100 if total else 0,
                            run_state="stopped",
                            current_index=sent,
                            total_count=total,
                            current_recipient="",
                            sent_count=sent,
                            force_report=True,
                        )
                        self.root.after(0, self._notify_batch_pause)
                        return
                    rem_limit = max(0, batch_end - sent) if batch_limit > 0 else 0
                    self._run_phone(recipients, msg_template, files, sent, rem_limit)
                    return
            self.log(f"오류: {e}")
            self._set_status(f"오류: {e}", run_state="error", sent_count=sent, force_report=True)
        finally:
            self.root.after(0, lambda: self.start_btn.config(state="normal" if self._can_send_online() else "disabled"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
            self.root.after(0, self._update_resume_button)
