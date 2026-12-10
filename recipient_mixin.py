"""카카오톡 경로 선택 + 이름 기반 수신자 목록 관리 (추가/수정/삭제/그룹/엑셀 붙여넣기)."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext, simpledialog


class RecipientMixin:
    # ── 카카오톡 경로 선택 ───────────────────────────
    def _pick_kakao(self):
        p = filedialog.askopenfilename(
            title="KakaoTalk.exe 선택",
            filetypes=[("실행 파일", "*.exe"), ("모든 파일", "*.*")],
        )
        if p:
            self.kakao_path.set(p)

    # ── 수신자 관리 ─────────────────────────────────
    def _refresh_count(self):
        n = len(self.tree.get_children())
        self.count_label.config(text=f"총 {n}명")
        if hasattr(self, "_sync_group_resume_state"):
            try:
                self._sync_group_resume_state()
            except Exception:
                pass

    def _renumber(self):
        for idx, item in enumerate(self.tree.get_children(), 1):
            vals = self.tree.item(item, "values")
            self.tree.item(item, values=(idx, vals[1], vals[2]))

    def _add_recipient(self):
        d = self.display_entry.get().strip()
        s = self.search_entry.get().strip()
        if not s:
            messagebox.showwarning("경고", "검색 이름을 입력해주세요")
            self.search_entry.focus()
            return
        if not d:
            d = s
        no = len(self.tree.get_children()) + 1
        self.tree.insert("", "end", values=(no, d, s))
        self.display_entry.delete(0, "end")
        self.search_entry.delete(0, "end")
        self.display_entry.focus()
        self._refresh_count()

    def _remove_recipient(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("알림", "삭제할 항목을 선택해주세요")
            return
        for item in sel:
            self.tree.delete(item)
        self._renumber()
        self._refresh_count()

    def _edit_selected_recipient(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("알림", "수정할 항목을 선택해주세요")
            return

        item = sel[0]
        vals = list(self.tree.item(item, "values"))
        while len(vals) < 3:
            vals.append("")

        dlg = tk.Toplevel(self.root)
        dlg.title("수신자 수정")
        dlg.geometry("420x180")
        dlg.transient(self.root)
        dlg.grab_set()

        display_var = tk.StringVar(value=str(vals[1]))
        search_var = tk.StringVar(value=str(vals[2]))

        form = ttk.Frame(dlg)
        form.pack(fill="both", expand=True, padx=16, pady=14)

        ttk.Label(form, text="표시 이름").grid(row=0, column=0, sticky="w", pady=5)
        display_entry = ttk.Entry(form, textvariable=display_var)
        display_entry.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=5)

        ttk.Label(form, text="검색 이름").grid(row=1, column=0, sticky="w", pady=5)
        search_entry = ttk.Entry(form, textvariable=search_var)
        search_entry.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=5)
        form.columnconfigure(1, weight=1)

        def save():
            display = display_var.get().strip()
            search = search_var.get().strip()
            if not search:
                messagebox.showwarning("경고", "검색 이름을 입력해주세요", parent=dlg)
                search_entry.focus()
                return
            if not display:
                display = search
            self.tree.item(item, values=(vals[0], display, search))
            dlg.destroy()

        button_frame = ttk.Frame(form)
        button_frame.grid(row=2, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(button_frame, text="저장", command=save).pack(side="right", padx=2)
        ttk.Button(button_frame, text="취소", command=dlg.destroy).pack(side="right", padx=2)

        display_entry.focus()
        display_entry.select_range(0, "end")
        display_entry.bind("<Return>", lambda _event: search_entry.focus())
        search_entry.bind("<Return>", lambda _event: save())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())

    def _update_group_combo(self):
        names = sorted(self.recipient_groups.keys())
        self.group_combo.config(values=names)
        if self.group_name.get() not in names:
            self.group_name.set(names[0] if names else "")

    def _replace_recipients(self, recipients):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, row in enumerate(recipients, 1):
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                display = str(row[0]).strip()
                search = str(row[1]).strip()
                if search:
                    if not display:
                        display = search
                    self.tree.insert("", "end", values=(idx, display, search))
        self._renumber()
        self._refresh_count()

    def _save_current_group(self):
        recipients = self._get_recipients()
        if not recipients:
            messagebox.showwarning("경고", "저장할 수신자 목록이 없습니다")
            return

        current = self.group_name.get().strip()
        name = simpledialog.askstring(
            "그룹 저장",
            "저장할 그룹 이름을 입력하세요",
            initialvalue=current,
            parent=self.root,
        )
        if not name:
            return
        name = name.strip()
        if not name:
            return

        if name in self.recipient_groups and not messagebox.askyesno(
            "확인",
            f"'{name}' 그룹을 현재 목록으로 덮어쓰시겠습니까?",
        ):
            return

        self.recipient_groups[name] = [[d, s] for d, s in recipients]
        self.group_name.set(name)
        self._update_group_combo()
        self._save_config(show_message=False)
        messagebox.showinfo("완료", f"'{name}' 그룹에 {len(recipients)}명이 저장되었습니다")

    def _load_selected_group(self):
        name = self.group_name.get().strip()
        if not name:
            messagebox.showinfo("알림", "불러올 그룹을 선택해주세요")
            return
        recipients = self.recipient_groups.get(name)
        if not recipients:
            messagebox.showwarning("경고", "저장된 그룹 목록을 찾을 수 없습니다")
            return
        if self.tree.get_children() and not messagebox.askyesno(
            "확인",
            f"현재 수신자 목록을 '{name}' 그룹으로 교체하시겠습니까?",
        ):
            return
        self._replace_recipients(recipients)
        self.log(f"수신자 그룹 불러오기: {name} ({len(recipients)}명)")

    def _delete_selected_group(self):
        name = self.group_name.get().strip()
        if not name:
            messagebox.showinfo("알림", "삭제할 그룹을 선택해주세요")
            return
        if name not in self.recipient_groups:
            messagebox.showwarning("경고", "저장된 그룹을 찾을 수 없습니다")
            return
        if not messagebox.askyesno("확인", f"'{name}' 그룹을 삭제하시겠습니까?"):
            return
        del self.recipient_groups[name]
        self._update_group_combo()
        self._save_config(show_message=False)
        messagebox.showinfo("완료", f"'{name}' 그룹이 삭제되었습니다")

    def _clear_recipients(self):
        if not self.tree.get_children():
            return
        if messagebox.askyesno("확인", "모든 수신자를 삭제하시겠습니까?"):
            for item in self.tree.get_children():
                self.tree.delete(item)
            self._refresh_count()

    def _paste_recipients(self):
        """대화상자로 탭 또는 | 구분 텍스트 붙여넣기."""
        dlg = tk.Toplevel(self.root)
        dlg.title("엑셀에서 붙여넣기")
        dlg.transient(self.root)
        dlg.minsize(500, 380)

        # 부모 창 기준으로 가운데 배치
        self.root.update_idletasks()
        parent_x = self.root.winfo_rootx()
        parent_y = self.root.winfo_rooty()
        parent_w = self.root.winfo_width()
        parent_h = self.root.winfo_height()
        dlg_w, dlg_h = 560, 460
        # 화면을 벗어나지 않도록 높이 제한
        screen_h = dlg.winfo_screenheight()
        if dlg_h > screen_h - 100:
            dlg_h = screen_h - 100
        dlg_x = parent_x + (parent_w - dlg_w) // 2
        dlg_y = parent_y + (parent_h - dlg_h) // 2
        # 화면 밖으로 나가지 않게 보정
        dlg_y = max(20, min(dlg_y, screen_h - dlg_h - 20))
        dlg.geometry(f"{dlg_w}x{dlg_h}+{max(20, dlg_x)}+{dlg_y}")

        # ── 1. 안내 라벨 (상단) ──
        ttk.Label(
            dlg,
            text="엑셀에서 A열(표시 이름) + B열(검색 이름) 두 열을 복사한 후 아래에 붙여넣으세요.\n"
            "한 줄에 한 명, 탭(Tab) 또는 | 로 구분됩니다.\n"
            "예: 김철수<TAB>철수형  또는  김철수|철수형",
            justify="left",
        ).pack(side="top", padx=10, pady=8, anchor="w")

        def apply_paste():
            content = text.get("1.0", "end-1c")
            added = 0
            for line in content.split("\n"):
                line = line.strip()
                if not line:
                    continue
                if "\t" in line:
                    parts = line.split("\t")
                elif "|" in line:
                    parts = line.split("|")
                else:
                    parts = [line]
                if len(parts) >= 2:
                    d, s = parts[0].strip(), parts[1].strip()
                else:
                    d = s = parts[0].strip()
                if not s:
                    continue
                if not d:
                    d = s
                no = len(self.tree.get_children()) + 1
                self.tree.insert("", "end", values=(no, d, s))
                added += 1
            self._refresh_count()
            dlg.destroy()
            messagebox.showinfo("완료", f"{added}명이 추가되었습니다")

        # ── 2. 버튼 (하단) - 먼저 pack 하여 항상 보이도록 보장 ──
        bf = ttk.Frame(dlg)
        bf.pack(side="bottom", fill="x", padx=10, pady=8)
        ttk.Button(bf, text="추가", command=apply_paste, width=12).pack(side="right", padx=2)
        ttk.Button(bf, text="취소", command=dlg.destroy, width=12).pack(side="right", padx=2)

        # 구분선
        ttk.Separator(dlg, orient="horizontal").pack(side="bottom", fill="x", padx=10, pady=(0, 4))

        # ── 3. 텍스트 영역 (남은 공간 채우기) - 마지막에 pack ──
        text = scrolledtext.ScrolledText(dlg, height=10, wrap="none")
        text.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        text.focus()

    def _get_recipients(self):
        result = []
        for item in self.tree.get_children():
            vals = self.tree.item(item, "values")
            if len(vals) >= 3:
                d, s = str(vals[1]).strip(), str(vals[2]).strip()
                if s:
                    if not d:
                        d = s
                    result.append((d, s))
        return result

    def _insert_recipients(self, recipients):
        added = 0
        existing = {
            (str(self.tree.item(i, "values")[1]), str(self.tree.item(i, "values")[2]))
            for i in self.tree.get_children()
        }
        for display, search in recipients:
            display = str(display).strip()
            search = str(search).strip()
            if not search:
                continue
            if not display:
                display = search
            key = (display, search)
            if key in existing:
                continue
            no = len(self.tree.get_children()) + 1
            self.tree.insert("", "end", values=(no, display, search))
            existing.add(key)
            added += 1
        self._refresh_count()
        return added
