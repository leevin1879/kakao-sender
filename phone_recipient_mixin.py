import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, simpledialog


class PhoneRecipientMixin:
    def _refresh_phone_count(self):
        if hasattr(self, "phone_count_label"):
            n = len(self.phone_tree.get_children())
            self.phone_count_label.config(text=f"총 {n}명")
        if hasattr(self, "_sync_group_resume_state"):
            try:
                self._sync_group_resume_state()
            except Exception:
                pass

    def _renumber_phone(self):
        for idx, item in enumerate(self.phone_tree.get_children(), 1):
            vals = list(self.phone_tree.item(item, "values"))
            while len(vals) < 4:
                vals.append("")
            self.phone_tree.item(item, values=(idx, vals[1], vals[2], vals[3]))

    def _update_phone_group_combo(self):
        if not hasattr(self, "phone_group_combo"):
            return
        names = sorted(self.phone_recipient_groups.keys())
        self.phone_group_combo.config(values=names)
        if self.phone_group_name.get() not in names:
            self.phone_group_name.set(names[0] if names else "")

    def _get_phone_autosave_group_name(self, fallback_display=""):
        current = ""
        try:
            current = self.phone_group_name.get().strip()
        except Exception:
            current = ""
        if current:
            return current

        names = sorted(self.phone_recipient_groups.keys())
        if names:
            return names[0]

        fallback = str(fallback_display).strip()
        return fallback or "기본"

    def _autosave_phone_group(self, fallback_display="", log_action="전화번호 수신자 자동 저장"):
        group_name = self._get_phone_autosave_group_name(fallback_display)
        recipients = [[d, s, p] for d, s, p in self._get_phone_recipients()]
        if recipients:
            self.phone_recipient_groups[group_name] = recipients
            self.phone_group_name.set(group_name)
        elif group_name in self.phone_recipient_groups:
            self.phone_recipient_groups[group_name] = []

        self._update_phone_group_combo()
        if self._save_config(show_message=False):
            self.log(f"{log_action}: {group_name} ({len(recipients)}명)")
            return True
        return False

    def _add_phone_recipient(self):
        display = self.phone_display_entry.get().strip()
        search = self.phone_search_entry.get().strip()
        phone = self.phone_number_entry.get().strip()
        if not display:
            messagebox.showwarning("경고", "표시 이름을 입력해주세요")
            self.phone_display_entry.focus()
            return
        if not search:
            search = display
        if not phone:
            messagebox.showwarning("경고", "전화번호를 입력해주세요")
            self.phone_number_entry.focus()
            return
        no = len(self.phone_tree.get_children()) + 1
        self.phone_tree.insert("", "end", values=(no, display, search, phone))
        self.phone_display_entry.delete(0, "end")
        self.phone_search_entry.delete(0, "end")
        self.phone_number_entry.delete(0, "end")
        self.phone_display_entry.focus()
        self._refresh_phone_count()
        self._autosave_phone_group(display, "전화번호 수신자 추가 저장")

    def _remove_phone_recipient(self):
        sel = self.phone_tree.selection()
        if not sel:
            messagebox.showinfo("알림", "삭제할 항목을 선택해주세요")
            return
        for item in sel:
            self.phone_tree.delete(item)
        self._renumber_phone()
        self._refresh_phone_count()
        self._autosave_phone_group(log_action="전화번호 수신자 삭제 저장")

    def _clear_phone_recipients(self):
        if not self.phone_tree.get_children():
            return
        if messagebox.askyesno("확인", "전화번호 수신자를 모두 삭제하시겠습니까?"):
            for item in self.phone_tree.get_children():
                self.phone_tree.delete(item)
            self._refresh_phone_count()
            self._autosave_phone_group(log_action="전화번호 수신자 전체 삭제 저장")

    def _replace_phone_recipients(self, recipients):
        for item in self.phone_tree.get_children():
            self.phone_tree.delete(item)

        next_idx = 1
        for row in recipients:
            if not isinstance(row, (list, tuple)):
                continue
            if len(row) >= 3:
                display = str(row[0]).strip() or str(row[1]).strip()
                search = str(row[1]).strip() or display
                phone = str(row[2]).strip()
            elif len(row) == 2:
                display = str(row[0]).strip()
                search = display
                phone = str(row[1]).strip()
            else:
                continue
            if display and search and phone:
                self.phone_tree.insert("", "end", values=(next_idx, display, search, phone))
                next_idx += 1
        self._refresh_phone_count()

    def _save_current_phone_group(self):
        recipients = self._get_phone_recipients()
        if not recipients:
            messagebox.showwarning("경고", "저장할 전화번호 수신자 목록이 없습니다")
            return

        current = self.phone_group_name.get().strip()
        name = simpledialog.askstring(
            "전화번호 그룹 저장",
            "저장할 전화번호 그룹 이름을 입력하세요",
            initialvalue=current,
            parent=self.root,
        )
        if not name:
            return
        name = name.strip()
        if not name:
            return

        if name in self.phone_recipient_groups and not messagebox.askyesno(
            "확인",
            f"'{name}' 전화번호 그룹을 현재 목록으로 덮어쓰시겠습니까?",
        ):
            return

        self.phone_recipient_groups[name] = [[d, s, p] for d, s, p in recipients]
        self.phone_group_name.set(name)
        self._update_phone_group_combo()
        self._save_config(show_message=False)
        messagebox.showinfo("완료", f"'{name}' 전화번호 그룹에 {len(recipients)}명이 저장되었습니다")

    def _load_selected_phone_group(self):
        name = self.phone_group_name.get().strip()
        if not name:
            messagebox.showinfo("알림", "불러올 전화번호 그룹을 선택해주세요")
            return
        recipients = self.phone_recipient_groups.get(name)
        if not recipients:
            messagebox.showwarning("경고", "저장된 전화번호 그룹 목록을 찾을 수 없습니다")
            return
        if self.phone_tree.get_children() and not messagebox.askyesno(
            "확인",
            f"현재 전화번호 수신자 목록을 '{name}' 그룹으로 교체하시겠습니까?",
        ):
            return
        self._replace_phone_recipients(recipients)
        self.log(f"전화번호 수신자 그룹 불러오기: {name} ({len(recipients)}명)")

    def _delete_selected_phone_group(self):
        name = self.phone_group_name.get().strip()
        if not name:
            messagebox.showinfo("알림", "삭제할 전화번호 그룹을 선택해주세요")
            return
        if name not in self.phone_recipient_groups:
            messagebox.showwarning("경고", "저장된 전화번호 그룹을 찾을 수 없습니다")
            return
        if not messagebox.askyesno("확인", f"'{name}' 전화번호 그룹을 삭제하시겠습니까?"):
            return
        del self.phone_recipient_groups[name]
        self._update_phone_group_combo()
        self._save_config(show_message=False)
        messagebox.showinfo("완료", f"'{name}' 전화번호 그룹이 삭제되었습니다")

    def _edit_selected_phone_recipient(self):
        sel = self.phone_tree.selection()
        if not sel:
            messagebox.showinfo("알림", "수정할 항목을 선택해주세요")
            return

        item = sel[0]
        vals = list(self.phone_tree.item(item, "values"))
        while len(vals) < 4:
            vals.append("")

        dlg = tk.Toplevel(self.root)
        dlg.title("전화번호 수신자 수정")
        dlg.geometry("480x220")
        dlg.transient(self.root)
        dlg.grab_set()

        display_var = tk.StringVar(value=str(vals[1]))
        search_var = tk.StringVar(value=str(vals[2]))
        phone_var = tk.StringVar(value=str(vals[3]))

        form = ttk.Frame(dlg)
        form.pack(fill="both", expand=True, padx=16, pady=14)

        ttk.Label(form, text="표시 이름").grid(row=0, column=0, sticky="w", pady=5)
        display_entry = ttk.Entry(form, textvariable=display_var)
        display_entry.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=5)
        ttk.Label(form, text="검색 이름").grid(row=1, column=0, sticky="w", pady=5)
        search_entry = ttk.Entry(form, textvariable=search_var)
        search_entry.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=5)
        ttk.Label(form, text="전화번호").grid(row=2, column=0, sticky="w", pady=5)
        phone_entry = ttk.Entry(form, textvariable=phone_var)
        phone_entry.grid(row=2, column=1, sticky="ew", padx=(10, 0), pady=5)
        form.columnconfigure(1, weight=1)

        def save():
            display = display_var.get().strip()
            search = search_var.get().strip()
            phone = phone_var.get().strip()
            if not display:
                messagebox.showwarning("경고", "표시 이름을 입력해주세요", parent=dlg)
                display_entry.focus()
                return
            if not search:
                search = display
            if not phone:
                messagebox.showwarning("경고", "전화번호를 입력해주세요", parent=dlg)
                phone_entry.focus()
                return
            self.phone_tree.item(item, values=(vals[0], display, search, phone))
            self._autosave_phone_group(display, "전화번호 수신자 수정 저장")
            dlg.destroy()

        button_frame = ttk.Frame(form)
        button_frame.grid(row=3, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(button_frame, text="저장", command=save).pack(side="right", padx=2)
        ttk.Button(button_frame, text="취소", command=dlg.destroy).pack(side="right", padx=2)

        display_entry.focus()
        display_entry.select_range(0, "end")
        display_entry.bind("<Return>", lambda _event: search_entry.focus())
        search_entry.bind("<Return>", lambda _event: phone_entry.focus())
        phone_entry.bind("<Return>", lambda _event: save())
        dlg.bind("<Escape>", lambda _event: dlg.destroy())

    def _paste_phone_recipients(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("전화번호 수신자 붙여넣기")
        dlg.transient(self.root)
        dlg.minsize(560, 400)

        self.root.update_idletasks()
        parent_x = self.root.winfo_rootx()
        parent_y = self.root.winfo_rooty()
        parent_w = self.root.winfo_width()
        parent_h = self.root.winfo_height()
        dlg_w, dlg_h = 620, 480
        screen_h = dlg.winfo_screenheight()
        dlg_h = min(dlg_h, screen_h - 100)
        dlg_x = parent_x + (parent_w - dlg_w) // 2
        dlg_y = max(20, min(parent_y + (parent_h - dlg_h) // 2, screen_h - dlg_h - 20))
        dlg.geometry(f"{dlg_w}x{dlg_h}+{max(20, dlg_x)}+{dlg_y}")

        ttk.Label(
            dlg,
            text="엑셀에서 표시 이름 / 검색 이름 / 전화번호 3열 또는 표시 이름 / 전화번호 2열을 복사해 붙여넣으세요.\n"
            "탭(Tab) 또는 | 구분을 지원합니다.\n"
            "예: 홍길동<TAB>홍길동 카카오<TAB>010-1234-5678",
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
                    parts = [p.strip() for p in line.split("\t")]
                elif "|" in line:
                    parts = [p.strip() for p in line.split("|")]
                else:
                    parts = [line]
                if len(parts) >= 3:
                    display, search, phone = parts[0], parts[1], parts[2]
                elif len(parts) >= 2:
                    display, search, phone = parts[0], parts[0], parts[1]
                else:
                    continue
                if not display or not search or not phone:
                    continue
                no = len(self.phone_tree.get_children()) + 1
                self.phone_tree.insert("", "end", values=(no, display, search, phone))
                added += 1
            self._refresh_phone_count()
            if added:
                first_display = ""
                try:
                    items = self.phone_tree.get_children()
                    if items:
                        first_display = str(self.phone_tree.item(items[0], "values")[1])
                except Exception:
                    first_display = ""
                self._autosave_phone_group(first_display, "전화번호 수신자 붙여넣기 저장")
            dlg.destroy()
            messagebox.showinfo("완료", f"{added}명이 추가되었습니다")

        bf = ttk.Frame(dlg)
        bf.pack(side="bottom", fill="x", padx=10, pady=8)
        ttk.Button(bf, text="추가", command=apply_paste, width=12).pack(side="right", padx=2)
        ttk.Button(bf, text="취소", command=dlg.destroy, width=12).pack(side="right", padx=2)
        ttk.Separator(dlg, orient="horizontal").pack(side="bottom", fill="x", padx=10, pady=(0, 4))

        text = scrolledtext.ScrolledText(dlg, height=10, wrap="none")
        text.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        text.focus()

    def _get_phone_recipients(self):
        result = []
        for item in self.phone_tree.get_children():
            vals = list(self.phone_tree.item(item, "values"))
            while len(vals) < 4:
                vals.append("")
            display = str(vals[1]).strip()
            search = str(vals[2]).strip() or display
            phone = str(vals[3]).strip()
            if display and search and phone:
                result.append((display, search, phone))
        return result
