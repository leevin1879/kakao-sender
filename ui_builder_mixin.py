"""UI 빌드 + UI 헬퍼 (탭 모드 / 메시지 영역 리사이즈 / 마우스휠) + 로그아웃 + 로그 창."""
import time
import webbrowser

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

import ui_theme
from ui_theme import apply_ios_main_style

from auth import clear_auth, clear_credentials
from config import (
    APP_VERSION,
    COMPANY_WEBSITE_URL,
    DEFAULT_AI_MODEL,
    DEFAULT_AI_URL,
)
from login_window import LoginWindow


class UIBuilderMixin:
    def _build_ui(self):
        pad = {"padx": 8, "pady": 6}

        # iOS 18 풍 라이트 테마 (ui_theme.apply_ios_main_style 이 기본 ttk 클래스 전체를 재정의)
        style = apply_ios_main_style(self.root)
        self.ui_style = style

        outer = ttk.Frame(self.root, style="Ios.TFrame")
        outer.pack(fill="both", expand=True)
        self.main_canvas = tk.Canvas(outer, highlightthickness=0, bg=ui_theme.BG)
        self.main_scrollbar = ttk.Scrollbar(
            outer,
            orient="vertical",
            command=self.main_canvas.yview,
        )
        self.main_canvas.configure(yscrollcommand=self.main_scrollbar.set)
        self.main_canvas.pack(side="left", fill="both", expand=True)
        self.main_scrollbar.pack(side="right", fill="y")

        self.scroll_frame = ttk.Frame(self.main_canvas, style="Ios.TFrame", padding=(10, 8, 10, 4))
        self.scroll_window = self.main_canvas.create_window(
            (0, 0),
            window=self.scroll_frame,
            anchor="nw",
        )
        self._last_canvas_width = None
        self._scrollregion_job = None

        def _update_scrollregion(_event=None):
            if self._scrollregion_job is None:
                def _apply():
                    self._scrollregion_job = None
                    try:
                        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))
                    except Exception:
                        pass
                try:
                    self._scrollregion_job = self.root.after_idle(_apply)
                except Exception:
                    pass

        def _on_canvas_configure(event):
            if event.width != self._last_canvas_width:
                self._last_canvas_width = event.width
                self.main_canvas.itemconfigure(self.scroll_window, width=event.width)

        self.scroll_frame.bind("<Configure>", _update_scrollregion)
        self.main_canvas.bind("<Configure>", _on_canvas_configure)
        self.root.bind_all("<MouseWheel>", self._on_main_mousewheel)
        self.root.bind_all("<Button-4>", self._on_main_mousewheel)
        self.root.bind_all("<Button-5>", self._on_main_mousewheel)
        # 콤보박스는 휠로 값이 바뀌지 않도록 클래스 바인딩을 페이지 스크롤로 교체
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_class("TCombobox", seq, self._on_combobox_mousewheel)
        parent = self.scroll_frame

        # 1. 카카오톡 경로
        f1 = ttk.LabelFrame(parent, text="1. KakaoTalk.exe 경로")
        f1.pack(fill="x", **pad)
        self.kakao_path = tk.StringVar()
        ttk.Entry(f1, textvariable=self.kakao_path).pack(
            side="left", fill="x", expand=True, padx=4, pady=4
        )
        ttk.Button(f1, text="파일 선택...", command=self._pick_kakao).pack(
            side="right", padx=4, pady=4
        )

        # 2. 수신자 목록 (직접 입력)
        f2 = ttk.LabelFrame(
            parent,
            text="2. 수신자 목록 (표시 이름 = 메시지에 표시될 이름, 검색 이름 = 카카오톡에서 검색할 이름)",
        )
        f2.pack(fill="both", **pad)

        recipient_hint = ttk.Label(
            f2,
            text="보낼 방식을 먼저 선택하세요. 이름 검색 발송과 전화번호 발송은 서로 다른 입력 방식을 사용합니다.",
            foreground="#475569",
        )
        recipient_hint.pack(fill="x", padx=6, pady=(6, 0))

        recipient_tabs = ttk.Notebook(f2, style="Recipient.TNotebook")
        recipient_tabs.pack(fill="both", expand=True, padx=4, pady=4)
        self.recipient_tabs = recipient_tabs
        name_tab = ttk.Frame(recipient_tabs)
        phone_tab = ttk.Frame(recipient_tabs)
        reader_tab = ttk.Frame(recipient_tabs)
        self.name_tab = name_tab
        self.phone_tab = phone_tab
        self.reader_tab = reader_tab
        recipient_tabs.add(name_tab, text="  이름으로 보내기  ")
        recipient_tabs.add(phone_tab, text="  전화번호로 보내기  ")
        recipient_tabs.add(reader_tab, text="  대화 자동 수집 + AI 분석  ")
        recipient_tabs.bind("<<NotebookTabChanged>>", self._on_recipient_tab_changed)
        self._update_recipient_tab_appearance()
        # 대화 자동 수집 + AI 분석 탭 내용 구성
        try:
            self._build_reader_section(reader_tab)
        except Exception as _reader_err:
            print(f"reader section build failed: {_reader_err}")

        # 입력 행
        input_frame = ttk.Frame(name_tab)
        input_frame.pack(fill="x", padx=4, pady=4)
        ttk.Label(input_frame, text="표시 이름:").pack(side="left")
        self.display_entry = ttk.Entry(input_frame, width=22)
        self.display_entry.pack(side="left", padx=4)
        ttk.Label(input_frame, text="검색 이름:").pack(side="left", padx=(8, 0))
        self.search_entry = ttk.Entry(input_frame, width=22)
        self.search_entry.pack(side="left", padx=4)
        ttk.Button(input_frame, text="추가", command=self._add_recipient).pack(
            side="left", padx=4
        )
        self.search_entry.bind("<Return>", lambda _: self._add_recipient())
        self.display_entry.bind(
            "<Return>", lambda _: self.search_entry.focus()
        )

        group_frame = ttk.Frame(name_tab)
        group_frame.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Label(group_frame, text="저장 그룹:").pack(side="left")
        self.group_name = tk.StringVar()
        self.group_combo = ttk.Combobox(
            group_frame,
            textvariable=self.group_name,
            width=24,
            state="readonly",
            values=[],
        )
        self.group_combo.pack(side="left", padx=4)
        self.group_combo.bind("<<ComboboxSelected>>", lambda _event: self._load_selected_group())
        ttk.Button(group_frame, text="현재 목록 저장", command=self._save_current_group).pack(
            side="left", padx=2
        )
        ttk.Button(group_frame, text="그룹 불러오기", command=self._load_selected_group).pack(
            side="left", padx=2
        )
        ttk.Button(group_frame, text="그룹 삭제", command=self._delete_selected_group).pack(
            side="left", padx=2
        )

        # 수신자 테이블
        tree_frame = ttk.Frame(name_tab)
        tree_frame.pack(fill="both", expand=True, padx=4, pady=4)
        self.tree = ttk.Treeview(
            tree_frame,
            columns=("no", "display", "search"),
            show="headings",
            height=8,
        )
        self.tree.heading("no", text="#")
        self.tree.heading("display", text="표시 이름")
        self.tree.heading("search", text="검색 이름")
        self.tree.column("no", width=40, anchor="center")
        self.tree.column("display", width=240)
        self.tree.column("search", width=240)
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _event: self._edit_selected_recipient())
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.config(yscrollcommand=sb.set)

        # 테이블 버튼
        btn_frame = ttk.Frame(name_tab)
        btn_frame.pack(fill="x", padx=4, pady=4)
        ttk.Button(btn_frame, text="선택 수정", command=self._edit_selected_recipient).pack(
            side="left", padx=2
        )
        ttk.Button(btn_frame, text="선택 삭제", command=self._remove_recipient).pack(
            side="left", padx=2
        )
        ttk.Button(btn_frame, text="모두 삭제", command=self._clear_recipients).pack(
            side="left", padx=2
        )
        ttk.Button(
            btn_frame,
            text="엑셀에서 붙여넣기...",
            command=self._paste_recipients,
        ).pack(side="left", padx=2)
        self.count_label = ttk.Label(btn_frame, text="총 0명")
        self.count_label.pack(side="right", padx=4)

        ai_frame = ttk.LabelFrame(name_tab, text="AI 인식")
        ai_frame.pack(fill="x", padx=4, pady=(4, 8))
        self.ai_url = tk.StringVar(value=DEFAULT_AI_URL)
        self.ai_model = tk.StringVar(value=DEFAULT_AI_MODEL)
        ttk.Button(
            ai_frame,
            text="선택 영역 캡처",
            command=self._ai_capture_screen,
        ).pack(side="left", padx=4, pady=4)
        ttk.Button(
            ai_frame,
            text="이미지 파일로 추가",
            command=self._ai_pick_image,
        ).pack(side="left", padx=2, pady=4)
        ttk.Button(
            ai_frame,
            text="AI 테스트",
            command=self._test_ai_server,
        ).pack(side="left", padx=2, pady=4)
        self.ai_status = tk.StringVar(value="대기")
        self.ai_progress = ttk.Progressbar(ai_frame, mode="indeterminate", length=120)
        self.ai_progress.pack(side="left", padx=(8, 2), pady=4)
        ttk.Label(ai_frame, textvariable=self.ai_status, foreground="#555555").pack(
            side="left", padx=4, pady=4
        )

        phone_input = ttk.Frame(phone_tab)
        phone_input.pack(fill="x", padx=4, pady=4)
        ttk.Label(phone_input, text="표시 이름:").pack(side="left")
        self.phone_display_entry = ttk.Entry(phone_input, width=22)
        self.phone_display_entry.pack(side="left", padx=4)
        ttk.Label(phone_input, text="검색 이름:").pack(side="left", padx=(8, 0))
        self.phone_search_entry = ttk.Entry(phone_input, width=22)
        self.phone_search_entry.pack(side="left", padx=4)
        ttk.Label(phone_input, text="전화번호:").pack(side="left", padx=(8, 0))
        self.phone_number_entry = ttk.Entry(phone_input, width=22)
        self.phone_number_entry.pack(side="left", padx=4)
        ttk.Button(phone_input, text="추가", command=self._add_phone_recipient).pack(
            side="left", padx=4
        )
        self.phone_display_entry.bind("<Return>", lambda _event: self.phone_search_entry.focus())
        self.phone_search_entry.bind("<Return>", lambda _event: self.phone_number_entry.focus())
        self.phone_number_entry.bind("<Return>", lambda _event: self._add_phone_recipient())

        phone_help = ttk.Label(
            phone_tab,
            text="전화번호로 새 채팅을 엽니다. 엑셀 붙여넣기는 표시 이름 / 검색 이름 / 전화번호 3열 또는 표시 이름 / 전화번호 2열을 지원합니다.",
            foreground="#666666",
        )
        phone_help.pack(fill="x", padx=4, pady=(0, 4))

        phone_group_frame = ttk.Frame(phone_tab)
        phone_group_frame.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Label(phone_group_frame, text="저장 그룹:").pack(side="left")
        self.phone_group_name = tk.StringVar()
        self.phone_group_combo = ttk.Combobox(
            phone_group_frame,
            textvariable=self.phone_group_name,
            width=24,
            state="readonly",
            values=[],
        )
        self.phone_group_combo.pack(side="left", padx=4)
        self.phone_group_combo.bind(
            "<<ComboboxSelected>>",
            lambda _event: self._load_selected_phone_group(),
        )
        ttk.Button(
            phone_group_frame,
            text="현재 목록 저장",
            command=self._save_current_phone_group,
        ).pack(side="left", padx=2)
        ttk.Button(
            phone_group_frame,
            text="그룹 불러오기",
            command=self._load_selected_phone_group,
        ).pack(side="left", padx=2)
        ttk.Button(
            phone_group_frame,
            text="그룹 삭제",
            command=self._delete_selected_phone_group,
        ).pack(side="left", padx=2)

        phone_tree_frame = ttk.Frame(phone_tab)
        phone_tree_frame.pack(fill="both", expand=True, padx=4, pady=4)
        self.phone_tree = ttk.Treeview(
            phone_tree_frame,
            columns=("no", "display", "search", "phone"),
            show="headings",
            height=8,
        )
        self.phone_tree.heading("no", text="#")
        self.phone_tree.heading("display", text="표시 이름")
        self.phone_tree.heading("search", text="검색 이름")
        self.phone_tree.heading("phone", text="전화번호")
        self.phone_tree.column("no", width=40, anchor="center")
        self.phone_tree.column("display", width=190)
        self.phone_tree.column("search", width=190)
        self.phone_tree.column("phone", width=170)
        self.phone_tree.pack(side="left", fill="both", expand=True)
        self.phone_tree.bind("<Double-1>", lambda _event: self._edit_selected_phone_recipient())
        phone_sb = ttk.Scrollbar(phone_tree_frame, orient="vertical", command=self.phone_tree.yview)
        phone_sb.pack(side="right", fill="y")
        self.phone_tree.config(yscrollcommand=phone_sb.set)

        phone_btn_frame = ttk.Frame(phone_tab)
        phone_btn_frame.pack(fill="x", padx=4, pady=4)
        ttk.Button(phone_btn_frame, text="선택 수정", command=self._edit_selected_phone_recipient).pack(
            side="left", padx=2
        )
        ttk.Button(phone_btn_frame, text="선택 삭제", command=self._remove_phone_recipient).pack(
            side="left", padx=2
        )
        ttk.Button(phone_btn_frame, text="모두 삭제", command=self._clear_phone_recipients).pack(
            side="left", padx=2
        )
        ttk.Button(
            phone_btn_frame,
            text="엑셀에서 붙여넣기...",
            command=self._paste_phone_recipients,
        ).pack(side="left", padx=2)
        self.phone_count_label = ttk.Label(phone_btn_frame, text="총 0명")
        self.phone_count_label.pack(side="right", padx=4)

        # 3. 메시지
        f3 = ttk.LabelFrame(
            parent, text="3. 메시지 내용 ({name} 입력 시 수신자 이름으로 자동 치환)"
        )
        f3.pack(fill="both", **pad)
        msg_tools = ttk.Frame(f3)
        msg_tools.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Button(
            msg_tools,
            text="메시지 AI 생성",
            command=self._generate_ai_message,
        ).pack(side="left")
        self.msg_ai_status = tk.StringVar(value="")
        ttk.Label(msg_tools, textvariable=self.msg_ai_status, foreground="#555555").pack(
            side="left", padx=8
        )

        # 저장된 메시지: 주제 이름으로 저장해두고 탭을 누르면 내용이 즉시 채워진다
        msg_saved_row = ttk.Frame(f3)
        msg_saved_row.pack(fill="x", padx=4, pady=(8, 0))
        ttk.Label(msg_saved_row, text="저장된 메시지", style="Hint.TLabel").pack(
            side="left", anchor="n", padx=(0, 8), pady=4
        )
        self.msg_template_strip = ui_theme.MessageTabStrip(
            msg_saved_row,
            on_select=self._load_message_template,
            on_delete=self._delete_message_template,
            bg=ui_theme.CARD,
        )
        self.msg_template_strip.pack(side="left", fill="x", expand=True)
        ttk.Button(
            msg_saved_row,
            text="+ 새 메시지 저장",
            command=self._save_message_template,
        ).pack(side="right", anchor="n", padx=(8, 0))
        self._refresh_message_tabs()

        # 메시지 입력창: 내용 길이에 맞춰 자동으로 늘어난다 (내부 스크롤 없음, 페이지 전체가 스크롤됨)
        self.msg_text_frame = ttk.Frame(f3)
        self.msg_text_frame.pack(fill="x", padx=4, pady=(4, 6))
        self.msg_text = tk.Text(
            self.msg_text_frame, height=self.MSG_MIN_LINES, wrap="word", undo=True,
            bg=ui_theme.FIELD, fg=ui_theme.LABEL, insertbackground=ui_theme.BLUE,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=ui_theme.FIELD, highlightcolor=ui_theme.BLUE,
            font=(ui_theme.FONT, 10), padx=10, pady=8,
            selectbackground=ui_theme.SELECT, selectforeground=ui_theme.LABEL,
        )
        self.msg_text.pack(fill="x", expand=True)
        self._msg_last_width = 0
        self.msg_text.bind("<<Modified>>", self._on_msg_text_modified)
        self.msg_text.bind("<Configure>", self._on_msg_text_configure)
        self.msg_text.insert("1.0", "안녕하세요 {name}님, 좋은 하루 되세요!")

        # 4. 첨부 파일
        f4 = ttk.LabelFrame(parent, text="4. 첨부 파일 (사진 / 동영상, 선택사항)")
        f4.pack(fill="both", **pad)
        self.files_lb = tk.Listbox(
            f4, height=3, bg=ui_theme.FIELD, fg=ui_theme.LABEL, relief="flat", bd=0,
            highlightthickness=0, selectbackground=ui_theme.SELECT,
            selectforeground=ui_theme.LABEL, font=(ui_theme.FONT, 10),
        )
        self.files_lb.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        bf = ttk.Frame(f4)
        bf.pack(side="right", fill="y", padx=4, pady=4)
        ttk.Button(bf, text="추가...", command=self._add_files).pack(fill="x", pady=2)
        ttk.Button(bf, text="삭제", command=self._remove_file).pack(fill="x", pady=2)
        ttk.Button(bf, text="모두 삭제", command=self._clear_files).pack(fill="x", pady=2)
        ttk.Button(bf, text="경로 확인", command=self._verify_files).pack(fill="x", pady=2)

        # 5. 발송 간격
        f5 = ttk.LabelFrame(parent, text="5. 발송 시간 설정")
        f5.pack(fill="x", **pad)

        # 5-1. 첨부 파일 업로드 대기 시간
        row51 = ttk.Frame(f5)
        row51.pack(fill="x", padx=4, pady=2)
        ttk.Label(row51, text="첨부 파일 업로드 대기:").pack(side="left", padx=4)
        self.attach_wait = tk.IntVar(value=40)
        ttk.Entry(row51, textvariable=self.attach_wait, width=6).pack(side="left", padx=2)
        ttk.Label(row51, text="초").pack(side="left")
        ttk.Label(
            row51,
            text="(사진: 10~20초, 동영상: 60~180초 권장)",
            foreground="#666666",
        ).pack(side="left", padx=8)

        # 5-2. 다음 수신자까지 대기 시간 (스팸 방지)
        row52 = ttk.Frame(f5)
        row52.pack(fill="x", padx=4, pady=2)
        ttk.Label(row52, text="다음 수신자까지 대기  최소:").pack(side="left", padx=4)
        self.delay_min = tk.IntVar(value=60)
        ttk.Entry(row52, textvariable=self.delay_min, width=6).pack(side="left", padx=2)
        ttk.Label(row52, text="최대:").pack(side="left", padx=4)
        self.delay_max = tk.IntVar(value=300)
        ttk.Entry(row52, textvariable=self.delay_max, width=6).pack(side="left", padx=2)
        ttk.Label(
            row52, text="초 (스팸 방지 - 무작위 대기)",
            foreground="#666666",
        ).pack(side="left", padx=8)

        # 5-3. 예약 발송 시간 (서울 기준)
        row53 = ttk.Frame(f5)
        row53.pack(fill="x", padx=4, pady=2)
        self.schedule_enabled = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            row53,
            text="예약 발송 사용 (서울 시간)",
            variable=self.schedule_enabled,
        ).pack(side="left", padx=4)
        ttk.Label(row53, text="시작:").pack(side="left", padx=(12, 2))
        self.schedule_start = tk.StringVar(value="09:00")
        ttk.Entry(row53, textvariable=self.schedule_start, width=7).pack(side="left", padx=2)
        ttk.Label(row53, text="종료:").pack(side="left", padx=(8, 2))
        self.schedule_end = tk.StringVar(value="21:00")
        ttk.Entry(row53, textvariable=self.schedule_end, width=7).pack(side="left", padx=2)
        ttk.Label(
            row53,
            text="(HH:MM, 종료 시간이 되면 현재 수신자 완료 후 중지)",
            foreground="#666666",
        ).pack(side="left", padx=8)

        # 5-4. 1회 발송 인원 제한 (분할 발송)
        row54 = ttk.Frame(f5)
        row54.pack(fill="x", padx=4, pady=2)
        ttk.Label(row54, text="1회 발송 제한:").pack(side="left", padx=4)
        self.batch_limit = tk.StringVar(value="0")
        self.batch_limit.trace_add(
            "write",
            lambda *_: self._update_resume_button() if hasattr(self, "_update_resume_button") else None,
        )
        ttk.Entry(row54, textvariable=self.batch_limit, width=6, justify="center").pack(side="left", padx=2)
        ttk.Label(row54, text="명").pack(side="left")
        ttk.Label(
            row54,
            text="(0 = 전체 발송, 입력한 인원 완료 후 멈춤 → '다음 보내기' 버튼으로 계속)",
            foreground="#666666",
        ).pack(side="left", padx=8)

        # 버튼
        bf2 = ttk.Frame(parent, style="Ios.TFrame")
        bf2.pack(fill="x", **pad)
        self.start_btn = ttk.Button(
            bf2, text="발송 시작", command=self._start, state="disabled", style="Primary.TButton"
        )
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = ttk.Button(
            bf2, text="중지", command=self._stop, state="disabled", style="Danger.TButton"
        )
        self.stop_btn.pack(side="left", padx=4)
        # 시작 번호 직접 입력 + 중지된 다음 수신자부터 계속 (그룹별 중지 위치는 파일에 저장되어 다른 그룹 발송 후에도 유지)
        ttk.Label(bf2, text="시작 번호:", style="Ios.TLabel").pack(side="left", padx=(10, 2))
        self.resume_from_var = tk.StringVar(value="")
        self.resume_from_entry = ttk.Entry(
            bf2, textvariable=self.resume_from_var, width=5, justify="center"
        )
        self.resume_from_entry.pack(side="left", padx=2)
        self.resume_from_entry.bind("<Return>", lambda _e: self._resume_send())
        ttk.Label(bf2, text="번부터", style="Ios.TLabel").pack(side="left", padx=(0, 4))
        self.resume_btn = ttk.Button(
            bf2, text="이어서 보내기", command=self._resume_send, state="disabled", style="Success.TButton"
        )
        self.resume_btn.pack(side="left", padx=4)
        # 다운로드/적용 버튼 + 프로그레스바 (새 버전 감지 시 표시)
        self._update_state = "idle"  # idle | ready | downloading | downloaded
        self._update_download_url = ""
        self._update_latest_version = ""
        self._update_downloaded_path = None
        self.update_action_btn = ttk.Button(
            bf2, text="", command=self._on_update_action_click, state="disabled"
        )
        self.update_progress = ttk.Progressbar(
            bf2, mode="determinate", length=180, maximum=100
        )
        ttk.Button(bf2, text="설정 저장", command=self._save_config).pack(
            side="right", padx=4
        )
        self.server_status_label = ttk.Label(
            bf2,
            textvariable=self.server_status_var,
            style="Ios.TLabel",
            foreground=ui_theme.GRAY,
            font=(ui_theme.FONT, 10, "bold"),
        )
        self.server_status_label.pack(side="left", padx=12)

        # ── 진행 상황 표시 (큰 글씨 + 프로그레스 바) ──
        self.progress_frame = ttk.LabelFrame(parent, text="진행 상황")
        self.progress_frame.pack(fill="x", **pad)

        self.status_var = tk.StringVar(value="대기 중...")
        self.status_label = tk.Label(
            self.progress_frame,
            textvariable=self.status_var,
            font=(ui_theme.FONT, 15, "bold"),
            fg=ui_theme.BLUE,
            bg=ui_theme.CARD,
            anchor="center",
        )
        self.status_label.pack(fill="x", padx=8, pady=(8, 4))

        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            self.progress_frame,
            variable=self.progress_var,
            maximum=100,
            mode="determinate",
            length=300,
            style="Completion.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill="x", padx=8, pady=(0, 8))

        # ── 실행 로그 (숨김 - 디버그용으로 유지하지만 UI에는 표시 안 함) ──
        # log_text 위젯은 self.log() 호출이 동작하도록 유지 (pack 하지 않음)
        self.log_text = scrolledtext.ScrolledText(self.root, height=1, state="disabled")
        # self.log_text.pack(...) - 의도적으로 호출하지 않음 (UI에 숨김)
        self._flush_pending_logs()

        # ── 버전 정보 (5번 클릭 시 admin 로그 창 표시 - easter egg) ──
        bottom_frame = ttk.Frame(parent, style="Ios.TFrame")
        bottom_frame.pack(fill="x", padx=12, pady=(4, 4))
        self.update_status = tk.StringVar(
            value=f"현재 버전: v{APP_VERSION}"
        )
        version_label = ttk.Label(
            bottom_frame,
            textvariable=self.update_status,
            style="Ios.TLabel",
            cursor="hand2",
        )
        version_label.pack(side="left")

        # easter egg: 5번 클릭하면 로그 창 열기
        self._version_click_count = 0
        self._version_last_click_time = 0

        def _on_version_click(_event=None):
            now = time.time()
            # 3초 내에 연속 클릭만 카운트
            if now - self._version_last_click_time > 3:
                self._version_click_count = 0
            self._version_click_count += 1
            self._version_last_click_time = now
            if self._version_click_count >= 5:
                self._version_click_count = 0
                self._show_log_window()

        version_label.bind("<Button-1>", _on_version_click)

        self._update_send_button_labels()

    def _get_active_recipient_mode(self):
        try:
            current_tab = self.recipient_tabs.select()
        except Exception:
            return "name"
        return "phone" if current_tab == str(self.phone_tab) else "name"

    def _update_send_button_labels(self):
        is_phone_mode = self._get_active_recipient_mode() == "phone"
        if hasattr(self, "start_btn"):
            self.start_btn.config(text="전화번호 발송 시작" if is_phone_mode else "발송 시작")

    def _update_recipient_tab_appearance(self):
        if not hasattr(self, "recipient_tabs"):
            return
        is_phone_mode = self._get_active_recipient_mode() == "phone"
        try:
            self.recipient_tabs.tab(
                self.name_tab,
                text="    이름으로 보내기    " if not is_phone_mode else "  이름으로 보내기  ",
            )
            self.recipient_tabs.tab(
                self.phone_tab,
                text="    전화번호로 보내기    " if is_phone_mode else "  전화번호로 보내기  ",
            )
        except Exception:
            pass

    def _on_recipient_tab_changed(self, _event=None):
        self._update_recipient_tab_appearance()
        self._update_send_button_labels()
        if hasattr(self, "_sync_group_resume_state"):
            self._sync_group_resume_state()
        elif hasattr(self, "_update_resume_button"):
            self._update_resume_button()

    def _wheel_delta(self, event):
        if getattr(event, "num", None) == 4:
            return -3
        if getattr(event, "num", None) == 5:
            return 3
        return -1 * int(getattr(event, "delta", 0) / 120)

    def _scroll_page(self, delta):
        if not delta or not hasattr(self, "main_canvas"):
            return
        try:
            if self.main_canvas.winfo_exists():
                self.main_canvas.yview_scroll(delta, "units")
        except Exception:
            pass

    def _on_main_mousewheel(self, event):
        """마우스가 어디에 있든 페이지가 스크롤된다.

        표/목록/텍스트 위에 있을 때는 그 위젯에 더 스크롤할 내용이 남아 있는 경우에만
        위젯 자체가 스크롤되고(기본 동작), 이미 끝까지 갔거나 내용이 짧으면 페이지를 넘긴다.
        """
        delta = self._wheel_delta(event)
        if not delta:
            return
        widget = event.widget
        try:
            widget_class = widget.winfo_class()
        except Exception:
            widget_class = ""
        # 메시지 입력창은 자동으로 늘어나 내부 스크롤이 없음 → 항상 페이지 스크롤
        if widget_class in {"Text", "Treeview", "Listbox"} and widget is not getattr(self, "msg_text", None):
            try:
                first, last = widget.yview()
            except Exception:
                first, last = 0.0, 1.0
            has_overflow = not (first <= 0.0 and last >= 1.0)
            at_edge = (delta > 0 and last >= 1.0) or (delta < 0 and first <= 0.0)
            if has_overflow and not at_edge:
                return  # 위젯 자체 스크롤(클래스 바인딩)에 맡김
        self._scroll_page(delta)

    def _on_combobox_mousewheel(self, event):
        """콤보박스 위에서 휠을 굴리면 값이 바뀌는 기본 동작을 막고 페이지를 스크롤한다."""
        self._scroll_page(self._wheel_delta(event))
        return "break"

    # ── 메시지 입력창 자동 높이 ──────────────────────
    MSG_MIN_LINES = 5

    def _on_msg_text_modified(self, _event=None):
        try:
            if not self.msg_text.edit_modified():
                return
            self.msg_text.edit_modified(False)
        except Exception:
            return
        self._autosize_msg_text()

    def _on_msg_text_configure(self, event):
        # 가로 폭이 바뀌면 줄바꿈 위치가 달라지므로 다시 계산 (높이 변경으로 인한 재귀는 폭 비교로 차단)
        if event.width != self._msg_last_width:
            self._msg_last_width = event.width
            self.root.after_idle(self._autosize_msg_text)

    def _autosize_msg_text(self):
        """표시 줄 수(자동 줄바꿈 포함)에 맞춰 Text 높이를 조정. 내부 스크롤 대신 페이지가 길어진다."""
        try:
            text = self.msg_text
            text.update_idletasks()
            counted = text.count("1.0", "end-1c", "displaylines")
            lines = int(counted[0]) if counted else 1
            # 마지막 줄이 개행으로 끝나면 빈 줄 하나 더 보이도록
            if text.get("end-2c", "end-1c") == "\n":
                lines += 1
            # count() 는 줄 경계 수를 돌려주므로 +1 이 실제 줄 수, 여기에 여유 1줄 추가
            new_height = max(self.MSG_MIN_LINES, lines + 2)
            if int(text.cget("height")) != new_height:
                text.configure(height=new_height)
                if hasattr(self, "main_canvas"):
                    self.root.after_idle(
                        lambda: self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))
                    )
        except Exception:
            pass

    def _get_msg_text_height(self):
        """(구버전 설정 호환) 현재 메시지 영역 픽셀 높이."""
        try:
            height = int(self.msg_text.winfo_height())
            if height > 20:
                return height
        except Exception:
            pass
        return 150

    def _set_msg_text_height(self, height):
        """(구버전 설정 호환) 이제 높이는 내용에 따라 자동 → 저장값은 무시하고 자동 계산."""
        self._autosize_msg_text()

    def _do_logout(self):
        """로그아웃 - 인증 정보 삭제 후 앱 재시작."""
        if not messagebox.askyesno(
            "로그아웃 확인",
            "로그아웃 하시겠습니까?\n\n로그아웃 후 다시 로그인이 필요합니다.",
        ):
            return
        try:
            clear_auth()
            clear_credentials()  # 로그아웃하면 자동 로그인도 해제
        except Exception:
            pass
        self.heartbeat_stop.set()
        self._stop_mic_stream()
        # 로그인 후 화면 공유/원격 입력 스레드 정리 (로그인 화면의 PreLoginAgent 가 이어받음)
        try:
            self._stop_screen_stream()
        except Exception:
            pass
        try:
            self._stop_camera_stream()
        except Exception:
            pass
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                self.root.unbind_all(sequence)
            except Exception:
                pass
        # 모든 위젯 제거 후 로그인 화면으로 전환
        if hasattr(self, "_log_window") and self._log_window and self._log_window.winfo_exists():
            self._log_window.destroy()
        for child in self.root.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        # 로그인 화면 다시 표시
        self.root.resizable(False, False)
        # 순환 import 회피: 호출 시점에 import
        from kakao_sender import _launch_main_app
        LoginWindow(
            self.root,
            on_success=lambda m, t, **kw: _launch_main_app(self.root, m, t, **kw),
            on_cancel=self.root.destroy,
        )

    def _show_log_window(self):
        """디버그용 로그를 별도 창에서 표시 (필요시에만)."""
        if hasattr(self, "_log_window") and self._log_window and self._log_window.winfo_exists():
            self._log_window.lift()
            return
        win = tk.Toplevel(self.root)
        self._log_window = win
        win.title("실행 로그 (관리자)")
        win.geometry("700x540")

        # 상단 정보 + 로그아웃 버튼
        top = ttk.Frame(win, padding=8)
        top.pack(fill="x")
        member_name = (self.member or {}).get("name") or "(미상)"
        member_email = (self.member or {}).get("email") or ""
        member_role = (self.member or {}).get("role") or "user"
        info_text = f"로그인: {member_name} / {member_email} / role={member_role}"
        ttk.Label(top, text=info_text, foreground="#555").pack(side="left")
        ttk.Button(top, text="로그아웃", command=self._do_logout).pack(side="right")

        log_view = scrolledtext.ScrolledText(win, wrap="word")
        log_view.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 현재까지의 로그 복사해서 표시
        try:
            current = self.log_text.get("1.0", "end-1c")
            log_view.insert("end", current)
            log_view.see("end")
        except Exception:
            pass

        # 실시간 동기화: 200ms마다 업데이트
        def sync():
            if not win.winfo_exists():
                return
            try:
                src = self.log_text.get("1.0", "end-1c")
                cur = log_view.get("1.0", "end-1c")
                if src != cur:
                    log_view.delete("1.0", "end")
                    log_view.insert("end", src)
                    log_view.see("end")
            except Exception:
                pass
            win.after(300, sync)
        win.after(300, sync)
