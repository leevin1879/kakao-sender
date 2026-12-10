"""iOS 18 풍 Tk 위젯 테마 (로그인 화면 등에서 공용).

Tk/ttk 만으로 최대한 iOS 느낌을 내기 위한 헬퍼:
  - 색상 팔레트 (iOS 시스템 컬러)
  - ttk.Style 설정 (평평한 입력창, 카드 프레임, 체크박스)
  - RoundedButton: Canvas 로 그린 둥근 모서리 버튼 (ttk.Button 은 둥글게 못 만듦)
"""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# iOS 시스템 컬러 (라이트 모드)
BG = "#F2F2F7"          # systemGroupedBackground
CARD = "#FFFFFF"        # secondarySystemGroupedBackground
FIELD = "#F2F2F7"       # 입력창 배경 (카드 안에서 살짝 들어간 느낌)
BLUE = "#007AFF"        # systemBlue
BLUE_PRESSED = "#0062CC"
RED = "#FF3B30"         # systemRed
GRAY = "#8E8E93"        # systemGray
GRAY2 = "#C7C7CC"       # systemGray3 (구분선)
LABEL = "#1C1C1E"       # label
SECONDARY = "#6E6E73"   # secondaryLabel
GREEN = "#34C759"

FONT = "Malgun Gothic"


def work_area(root):
    """모니터 작업 영역 (x, y, w, h) — 작업 표시줄 제외. 창이 그 아래로 내려가 하단이 가려지는 것 방지."""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        SPI_GETWORKAREA = 0x0030
        if ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 48


def title_bar_height(root):
    """창 제목 표시줄 + 테두리 높이 추정 (DPI 반영)."""
    try:
        scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        scale = 1.0
    return int(40 * scale)


def apply_ios_style(root):
    """ttk 스타일을 iOS 풍으로 설정. 창 배경도 함께 바꾼다."""
    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")  # borderwidth/fieldbackground 를 자유롭게 바꿀 수 있는 테마
    except tk.TclError:
        pass

    style.configure("Ios.TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)

    style.configure("Title.TLabel", background=CARD, foreground=LABEL, font=(FONT, 22, "bold"))
    style.configure("Subtitle.TLabel", background=CARD, foreground=SECONDARY, font=(FONT, 10))
    style.configure("Version.TLabel", background=CARD, foreground=BLUE, font=(FONT, 10, "bold"))
    style.configure("Field.TLabel", background=CARD, foreground=SECONDARY, font=(FONT, 9))
    style.configure("Error.TLabel", background=CARD, foreground=RED, font=(FONT, 9))
    style.configure("Footer.TLabel", background=BG, foreground=GRAY, font=(FONT, 8))

    style.configure(
        "Ios.TEntry",
        fieldbackground=FIELD,
        background=FIELD,
        foreground=LABEL,
        bordercolor=FIELD,
        lightcolor=FIELD,
        darkcolor=FIELD,
        borderwidth=0,
        relief="flat",
        padding=(12, 8),
        insertcolor=BLUE,
    )
    style.map(
        "Ios.TEntry",
        bordercolor=[("focus", BLUE)],
        lightcolor=[("focus", BLUE)],
        darkcolor=[("focus", BLUE)],
    )

    style.configure(
        "Ios.TCheckbutton",
        background=CARD,
        foreground=LABEL,
        font=(FONT, 9),
        focuscolor=CARD,
        indicatorcolor=CARD,
        indicatormargin=(0, 0, 8, 0),
    )
    style.map(
        "Ios.TCheckbutton",
        background=[("active", CARD)],
        indicatorcolor=[("selected", BLUE), ("!selected", "#FFFFFF")],
        indicatorrelief=[("selected", "flat")],
    )
    return style


def _rounded_rect_points(x1, y1, x2, y2, r):
    """smooth=True 폴리곤용 둥근 사각형 좌표."""
    return [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]


class RoundedButton(tk.Canvas):
    """iOS 풍 둥근 버튼. ttk.Button 처럼 config(text=, state=) 를 지원한다.

    kind="filled": 파란 배경 + 흰 글씨 (기본 동작)
    kind="tinted": 연한 파란 배경 + 파란 글씨 (보조 동작)
    kind="plain" : 배경 없음 + 회색/파란 글씨 (취소/종료)
    """

    def __init__(self, master, text, command=None, kind="filled", height=44, radius=12,
                 font=(FONT, 11, "bold"), bg=CARD):
        # width=1: Canvas 기본 요청 폭(378)이 너무 커서 가로로 나란히 pack 하면 뒤 버튼이 밀려나 사라짐.
        # 실제 폭은 pack(fill="x") 가 정한다.
        super().__init__(master, width=1, height=height, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self._text = text
        self._command = command
        self._kind = kind
        self._radius = radius
        self._font = font
        self._state = "normal"
        self._pressed = False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", lambda _e: self._draw(hover=True))
        self.bind("<Leave>", lambda _e: self._draw())

    def _colors(self, hover=False):
        disabled = self._state == "disabled"
        if self._kind == "filled":
            fill = BLUE_PRESSED if self._pressed else BLUE
            if disabled:
                fill = "#A5CBFF"
            return fill, "#FFFFFF"
        if self._kind == "tinted":
            fill = "#D6E8FF" if (self._pressed or hover) else "#E5F0FF"
            return fill, (GRAY if disabled else BLUE)
        # plain
        fill = "#ECECF1" if (self._pressed or hover) else self["bg"]
        return fill, (GRAY2 if disabled else SECONDARY)

    def _draw(self, hover=False):
        self.delete("all")
        w = max(self.winfo_width(), 1)
        h = max(self.winfo_height(), 1)
        fill, fg = self._colors(hover)
        self.create_polygon(
            _rounded_rect_points(1, 1, w - 1, h - 1, self._radius),
            smooth=True, fill=fill, outline=fill,
        )
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

    def _on_press(self, _e):
        if self._state == "disabled":
            return
        self._pressed = True
        self._draw()

    def _on_release(self, e):
        if not self._pressed:
            return
        self._pressed = False
        self._draw()
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        if inside and self._state != "disabled" and self._command:
            self._command()

    # ttk.Button 호환 API
    def config(self, **kw):
        if "text" in kw:
            self._text = kw.pop("text")
        if "state" in kw:
            self._state = kw.pop("state")
            self.configure(cursor="arrow" if self._state == "disabled" else "hand2")
        if "command" in kw:
            self._command = kw.pop("command")
        if kw:
            super().config(**kw)
        self._draw()

    configure = config

    def __getitem__(self, key):
        if key == "state":
            return self._state
        if key == "text":
            return self._text
        return super().__getitem__(key)


class RoundedCard(tk.Canvas):
    """둥근 모서리 흰 카드. self.body (ttk.Frame, Card.TFrame) 안에 위젯을 배치하면 된다."""

    def __init__(self, master, radius=20, pad=24, bg=BG, fill=CARD):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self._radius = radius
        self._pad = pad
        self._fill = fill
        self.body = ttk.Frame(self, style="Card.TFrame")
        self._win = self.create_window(pad, pad, window=self.body, anchor="nw")
        self.bind("<Configure>", self._on_configure)
        self.body.bind("<Configure>", lambda _e: self._fit_height())

    def _on_configure(self, _e):
        w = self.winfo_width()
        self.itemconfigure(self._win, width=max(1, w - 2 * self._pad))
        self._redraw()

    def _fit_height(self):
        need = self.body.winfo_reqheight() + 2 * self._pad
        if abs(int(self["height"]) - need) > 1:
            self.configure(height=need)
        self._redraw()

    def _redraw(self):
        self.delete("card")
        w = max(self.winfo_width(), 1)
        h = max(self.winfo_height(), 1)
        self.create_polygon(
            _rounded_rect_points(0, 0, w, h, self._radius),
            smooth=True, fill=self._fill, outline=self._fill, tags="card",
        )
        self.tag_lower("card")


class IosSwitch(tk.Canvas):
    """iOS 토글 스위치 (51x31). tk.BooleanVar 와 연동된다."""

    def __init__(self, master, variable, command=None, bg=CARD, scale=1.0):
        self.W, self.H = int(51 * scale), int(31 * scale)
        super().__init__(master, width=self.W, height=self.H, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self.variable = variable
        self._command = command
        self.bind("<Button-1>", self._toggle)
        self.variable.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _toggle(self, _e=None):
        self.variable.set(not self.variable.get())
        if self._command:
            self._command()

    def _draw(self):
        self.delete("all")
        on = bool(self.variable.get())
        track = GREEN if on else "#E9E9EB"
        r = self.H / 2
        self.create_polygon(_rounded_rect_points(0, 0, self.W, self.H, r), smooth=True,
                            fill=track, outline=track)
        knob_x = self.W - r if on else r
        pad = 2
        self.create_oval(knob_x - r + pad, pad, knob_x + r - pad, self.H - pad,
                         fill="#FFFFFF", outline="#DDDDDD")


# ─────────────────────────────────────────────────────────────
# 메인 화면용: 기본 ttk 클래스 전체를 iOS 풍으로 (위젯 코드는 거의 그대로 두고 스타일만 교체)
# ─────────────────────────────────────────────────────────────
BLUE_TINT = "#E5F0FF"
BLUE_TINT_HOVER = "#D6E8FF"
RED_TINT = "#FFE5E3"
RED_TINT_HOVER = "#FFD2CF"
SEPARATOR = "#E5E5EA"
SELECT = "#D6E8FF"


def apply_ios_main_style(root):
    """메인 앱(ui_builder_mixin) 전체에 적용. 반환값: ttk.Style."""
    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    base_font = (FONT, 10)
    bold_font = (FONT, 10, "bold")
    style.configure(".", font=base_font, background=CARD, foreground=LABEL)

    # 프레임: 기본은 카드(흰색). 바깥 배경용은 Ios.TFrame
    style.configure("TFrame", background=CARD)
    style.configure("Ios.TFrame", background=BG)

    # 섹션 카드: 흰 배경 + 얇은 회색 테두리, 제목은 굵게
    style.configure(
        "TLabelframe",
        background=CARD,
        bordercolor=SEPARATOR,
        lightcolor=CARD,
        darkcolor=CARD,
        borderwidth=1,
        relief="solid",
        padding=(12, 8, 12, 10),
    )
    style.configure("TLabelframe.Label", background=CARD, foreground=LABEL, font=(FONT, 11, "bold"))

    style.configure("TLabel", background=CARD, foreground=LABEL, font=base_font)
    style.configure("Ios.TLabel", background=BG, foreground=SECONDARY, font=base_font)
    style.configure("Hint.TLabel", background=CARD, foreground=SECONDARY, font=(FONT, 9))

    # 버튼: 기본 = 연한 파랑 tinted, Primary = 파랑, Danger = 연한 빨강
    style.configure(
        "TButton",
        background=BLUE_TINT,
        foreground=BLUE,
        font=bold_font,
        borderwidth=0,
        focusthickness=0,
        focuscolor=BLUE_TINT,
        padding=(14, 7),
        relief="flat",
    )
    style.map(
        "TButton",
        background=[("disabled", "#F2F2F7"), ("pressed", BLUE_TINT_HOVER), ("active", BLUE_TINT_HOVER)],
        foreground=[("disabled", GRAY2)],
    )
    style.configure("Primary.TButton", background=BLUE, foreground="#FFFFFF", padding=(22, 9), font=(FONT, 11, "bold"))
    style.map(
        "Primary.TButton",
        background=[("disabled", "#A5CBFF"), ("pressed", BLUE_PRESSED), ("active", "#1A86FF")],
        foreground=[("disabled", "#FFFFFF")],
    )
    style.configure("Success.TButton", background="#DFF7E5", foreground="#1E8E3E", padding=(22, 9), font=(FONT, 11, "bold"))
    style.map(
        "Success.TButton",
        background=[("disabled", "#F2F2F7"), ("pressed", "#C6F0D2"), ("active", "#C6F0D2")],
        foreground=[("disabled", GRAY2)],
    )
    style.configure("Danger.TButton", background=RED_TINT, foreground=RED, padding=(22, 9), font=(FONT, 11, "bold"))
    style.map(
        "Danger.TButton",
        background=[("disabled", "#F2F2F7"), ("pressed", RED_TINT_HOVER), ("active", RED_TINT_HOVER)],
        foreground=[("disabled", GRAY2)],
    )

    # 입력창 / 콤보박스: 평평한 연회색 필드, 포커스 시 파란 테두리
    for cls in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(
            cls,
            fieldbackground=FIELD,
            background=FIELD,
            foreground=LABEL,
            bordercolor=FIELD,
            lightcolor=FIELD,
            darkcolor=FIELD,
            arrowcolor=SECONDARY,
            borderwidth=1,
            relief="flat",
            padding=(8, 6),
            insertcolor=BLUE,
        )
        style.map(
            cls,
            bordercolor=[("focus", BLUE)],
            lightcolor=[("focus", BLUE)],
            darkcolor=[("focus", BLUE)],
            fieldbackground=[("readonly", FIELD), ("disabled", "#FAFAFA")],
        )

    style.configure("TCheckbutton", background=CARD, foreground=LABEL, font=base_font, focuscolor=CARD)
    style.map("TCheckbutton", background=[("active", CARD)], indicatorcolor=[("selected", BLUE)])
    style.configure("TRadiobutton", background=CARD, foreground=LABEL, font=base_font, focuscolor=CARD)
    style.map("TRadiobutton", background=[("active", CARD)], indicatorcolor=[("selected", BLUE)])

    # 표 (수신자 목록): 흰 배경, 행 높이 넉넉히, 헤더는 연회색, 선택은 연파랑
    style.configure(
        "Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=LABEL,
        rowheight=28,
        borderwidth=0,
        relief="flat",
        font=base_font,
    )
    style.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", LABEL)])
    style.configure(
        "Treeview.Heading",
        background=FIELD,
        foreground=SECONDARY,
        font=(FONT, 9, "bold"),
        borderwidth=0,
        relief="flat",
        padding=(6, 6),
    )
    style.map("Treeview.Heading", background=[("active", SEPARATOR)])

    # 탭 (이름/전화번호/대화 수집): 알약 모양 세그먼트 느낌
    style.configure("TNotebook", background=CARD, borderwidth=0, tabmargins=(0, 0, 0, 8))
    style.configure("TNotebook.Tab", background=FIELD, foreground=LABEL, padding=(18, 8), font=bold_font, borderwidth=0)
    style.map(
        "TNotebook.Tab",
        background=[("selected", BLUE), ("active", BLUE_TINT_HOVER), ("!selected", FIELD)],
        foreground=[("selected", "#FFFFFF"), ("!selected", LABEL)],
        padding=[("selected", (26, 10)), ("!selected", (18, 8))],
    )
    style.configure("Recipient.TNotebook", background=CARD, borderwidth=0, tabmargins=(0, 0, 0, 8))
    style.configure("Recipient.TNotebook.Tab", background=FIELD, foreground=LABEL, padding=(18, 8), font=bold_font, borderwidth=0)
    style.map(
        "Recipient.TNotebook.Tab",
        background=[("selected", BLUE), ("active", BLUE_TINT_HOVER), ("!selected", FIELD)],
        foreground=[("selected", "#FFFFFF"), ("active", LABEL), ("!selected", LABEL)],
        padding=[("selected", (26, 10)), ("!selected", (18, 8))],
    )

    # 진행 바 / 스크롤바
    style.configure("Horizontal.TProgressbar", troughcolor=SEPARATOR, background=BLUE, borderwidth=0, thickness=10)
    style.configure("Completion.Horizontal.TProgressbar", troughcolor=SEPARATOR, background=BLUE, borderwidth=0, thickness=14)
    # 스크롤바: 사용자가 쉽게 보고 잡을 수 있도록 두껍게 (DPI 반영), 진한 회색 썸 + 연한 트랙
    try:
        scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        scale = 1.0
    sb_width = int(18 * scale)
    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background=GRAY,
            troughcolor=SEPARATOR,
            bordercolor=SEPARATOR,
            lightcolor=GRAY,
            darkcolor=GRAY,
            arrowcolor="#FFFFFF",
            arrowsize=sb_width,
            width=sb_width,
            borderwidth=0,
            relief="flat",
            gripcount=0,
        )
        style.map(
            f"{orient}.TScrollbar",
            background=[("pressed", "#5C5C60"), ("active", "#6E6E73")],
        )
    style.configure("TSeparator", background=SEPARATOR)
    return style


# ─────────────────────────────────────────────────────────────
# 저장된 메시지 탭 (주제 이름을 누르면 내용을 즉시 불러오는 알약 모양 탭들)
# ─────────────────────────────────────────────────────────────
class MessageChip(tk.Canvas):
    """탭 하나(주제 이름 + 삭제 ×). 왼쪽 클릭 = 불러오기, × 클릭 = 삭제."""

    PADX = 12
    PADY = 7
    CLOSE_W = 20

    def __init__(self, master, text, active=False, on_select=None, on_delete=None, bg=CARD):
        weight = "bold" if active else "normal"
        self._font = tkfont.Font(family=FONT, size=10, weight=weight)
        text_w = self._font.measure(text)
        h = self._font.metrics("linespace") + self.PADY * 2
        w = text_w + self.PADX * 2 + self.CLOSE_W
        super().__init__(master, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.topic = text
        self.active = active
        self._on_select = on_select
        self._on_delete = on_delete
        self._chip_w, self._chip_h = w, h
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda _e: self._draw(hover=True))
        self.bind("<Leave>", lambda _e: self._draw(hover=False))
        self._draw()

    def _draw(self, hover=False):
        self.delete("all")
        w, h = self._chip_w, self._chip_h
        if self.active:
            fill = BLUE
        elif hover:
            fill = BLUE_TINT_HOVER
        else:
            fill = FIELD
        fg = "#FFFFFF" if self.active else LABEL
        self.create_polygon(
            _rounded_rect_points(0, 0, w, h, h // 2), smooth=True, fill=fill, outline=fill
        )
        self.create_text(self.PADX, h // 2, text=self.topic, fill=fg, font=self._font, anchor="w")
        close_fg = "#FFFFFF" if self.active else GRAY
        self.create_text(
            w - self.CLOSE_W // 2 - 4, h // 2, text="×", fill=close_fg, font=(FONT, 12, "bold")
        )

    def _on_click(self, event):
        if event.x >= self._chip_w - self.CLOSE_W:
            if self._on_delete:
                self._on_delete(self.topic)
        elif self._on_select:
            self._on_select(self.topic)


class MessageTabStrip(tk.Frame):
    """저장된 메시지 주제 탭 모음. 폭이 좁으면 자동으로 다음 줄로 줄바꿈된다."""

    def __init__(self, master, on_select, on_delete, bg=CARD, empty_text="저장된 메시지가 없습니다"):
        super().__init__(master, bg=bg, height=24)
        self._on_select = on_select
        self._on_delete = on_delete
        self._bg = bg
        self._empty_text = empty_text
        self._topics = []
        self._chips = []
        self._empty_label = None
        self.bind("<Configure>", lambda _e: self._reflow())

    def set_topics(self, topics, active=None):
        for c in self._chips:
            c.destroy()
        self._chips = []
        if self._empty_label is not None:
            self._empty_label.destroy()
            self._empty_label = None
        self._topics = list(topics)
        if not self._topics:
            self._empty_label = tk.Label(
                self, text=self._empty_text, bg=self._bg, fg=GRAY, font=(FONT, 9)
            )
            self._empty_label.place(x=0, y=4)
            self.configure(height=24)
            return
        for name in self._topics:
            chip = MessageChip(
                self,
                name,
                active=(name == active),
                on_select=self._on_select,
                on_delete=self._on_delete,
                bg=self._bg,
            )
            self._chips.append(chip)
        self._reflow()
        self.after_idle(self._reflow)

    def _reflow(self):
        width = self.winfo_width()
        if width <= 1 or not self._chips:
            return
        x, y, row_h, gap = 0, 0, 0, 8
        for chip in self._chips:
            cw, ch = chip._chip_w, chip._chip_h
            if x + cw > width and x > 0:
                x = 0
                y += row_h + gap
                row_h = 0
            chip.place(x=x, y=y)
            x += cw + gap
            row_h = max(row_h, ch)
        self.configure(height=y + row_h)
