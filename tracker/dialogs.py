"""テーマ適用のカード型ダイアログ.

標準の tkinter.simpledialog / messagebox を置き換える、ポップアップや設定と
トーンの揃ったカード基調のモーダルダイアログ群。日付入力・期間入力・通知に対応。
(ファイル保存先・フォルダ選択は OS 標準ダイアログを使う方が自然なので対象外)
"""

from __future__ import annotations

from datetime import date, timedelta

from . import icons

FAM = "Yu Gothic UI"


def _shell(parent, theme, title, icon, chip):
    """ダイアログの土台(ウィンドウ+カード+ヘッダー)を作り、部品を返す。"""
    import tkinter as tk
    from tkinter import ttk
    c = theme.c
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=c("window"))
    win.resizable(False, False)
    # 親(ルート)は withdraw されているため transient にはせず、最前面で確実に表示する。
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass
    imgs = []
    card = ttk.Frame(win, style="Card.TFrame", padding=20)
    card.pack(fill="both", expand=True, padx=14, pady=14)
    head = ttk.Frame(card, style="Card.TFrame")
    head.pack(fill="x", pady=(0, 12))
    ph = icons.tk_chip(icon, 38, c("chip_" + chip), c("chip_" + chip + "_bg"))
    imgs.append(ph)
    tk.Label(head, image=ph, bg=c("surface")).pack(side="left")
    ttk.Label(head, text=title, style="H2.TLabel").pack(side="left", padx=10)
    body = ttk.Frame(card, style="Card.TFrame")
    body.pack(fill="x")
    win._imgs = imgs            # GC 防止
    return win, card, body


def _center(win):
    win.update_idletasks()
    p = win.master
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    try:
        pw, ph = p.winfo_width(), p.winfo_height()
        px, py = p.winfo_rootx(), p.winfo_rooty()
    except Exception:
        pw = 0
    if pw and pw > 1:
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
    else:
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 3
    win.geometry(f"+{max(0, int(x))}+{max(0, int(y))}")


def _modal(win):
    _center(win)
    try:
        win.deiconify()
        win.lift()
        win.focus_force()
        win.update_idletasks()
        win.grab_set()
    except Exception:
        pass
    win.wait_window()


# ---------------------------------------------------------------------------
# 日付パース & カレンダー
# ---------------------------------------------------------------------------
def parse_flexible_date(s):
    """yyyymmdd / yymmdd / yyyy/mm/dd / yy/mm/dd / yyyy-mm-dd 等を date に変換。
    解釈できなければ None。2桁年は 2000 年代として扱う。"""
    import re
    s = (s or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{2,4})[/\-.](\d{1,2})[/\-.](\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        digits = re.sub(r"\D", "", s)
        if len(digits) == 8:        # yyyymmdd
            y, mo, d = int(digits[:4]), int(digits[4:6]), int(digits[6:8])
        elif len(digits) == 6:      # yymmdd
            y, mo, d = 2000 + int(digits[:2]), int(digits[2:4]), int(digits[4:6])
        else:
            return None
    if y < 100:
        y += 2000
    try:
        return date(y, mo, d)
    except ValueError:
        return None


_WEEK_JP = ["日", "月", "火", "水", "木", "金", "土"]


class _Calendar:
    """テーマ配色の自作カレンダー(月グリッド)。日付クリックで on_pick(date)。"""

    def __init__(self, owner_win, theme, anchor, initial, on_pick):
        import tkinter as tk
        self.theme = theme
        self.on_pick = on_pick
        self.owner = owner_win
        d0 = initial or date.today()
        self.year, self.month = d0.year, d0.month
        c = theme.c
        self.win = tk.Toplevel(owner_win)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=c("border"))
        self.frame = tk.Frame(self.win, bg=c("surface"))
        self.frame.pack(padx=1, pady=1)
        self._build()
        try:
            x = anchor.winfo_rootx()
            y = anchor.winfo_rooty() + anchor.winfo_height() + 3
            self.win.geometry(f"+{int(x)}+{int(y)}")
        except Exception:
            pass
        try:
            self.win.grab_set()
        except Exception:
            pass
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.bind("<FocusOut>", lambda e: self.win.after(150, self._maybe_close))

    def _maybe_close(self):
        try:
            if self.win.focus_displayof() is None:
                self.close()
        except Exception:
            self.close()

    def close(self):
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        try:
            self.owner.grab_set()      # 親ダイアログのモーダルを復帰
        except Exception:
            pass

    def _shift(self, delta):
        m = self.month - 1 + delta
        self.year += m // 12
        self.month = m % 12 + 1
        self._build()

    def _build(self):
        import tkinter as tk
        import calendar as _cal
        for w in self.frame.winfo_children():
            w.destroy()
        c = self.theme.c
        head = tk.Frame(self.frame, bg=c("surface"))
        head.pack(fill="x", padx=10, pady=(10, 6))
        prev = tk.Label(head, text="◀", bg=c("surface"), fg=c("text"),
                        cursor="hand2", font=(FAM, 13))
        prev.pack(side="left")
        prev.bind("<Button-1>", lambda e: self._shift(-1))
        tk.Label(head, text=f"{self.year}年 {self.month}月", bg=c("surface"),
                 fg=c("text"), font=(FAM, 13, "bold")).pack(side="left", expand=True)
        nxt = tk.Label(head, text="▶", bg=c("surface"), fg=c("text"),
                       cursor="hand2", font=(FAM, 13))
        nxt.pack(side="right")
        nxt.bind("<Button-1>", lambda e: self._shift(1))

        grid = tk.Frame(self.frame, bg=c("surface"))
        grid.pack(padx=10, pady=(0, 10))
        for i, wd in enumerate(_WEEK_JP):
            fg = "#E2483D" if i == 0 else ("#3B82F6" if i == 6 else c("text_secondary"))
            tk.Label(grid, text=wd, bg=c("surface"), fg=fg, width=3,
                     font=(FAM, 10)).grid(row=0, column=i, padx=1, pady=1)
        today = date.today()
        weeks = _cal.Calendar(firstweekday=6).monthdayscalendar(self.year, self.month)
        for r, week in enumerate(weeks, start=1):
            for col, day in enumerate(week):
                if day == 0:
                    continue
                d = date(self.year, self.month, day)
                is_today = (d == today)
                bg = c("accent") if is_today else c("surface")
                fg = c("accent_text") if is_today else c("text")
                cell = tk.Label(grid, text=str(day), bg=bg, fg=fg, width=3,
                                cursor="hand2", font=(FAM, 11), padx=2, pady=3)
                cell.grid(row=r, column=col, padx=1, pady=1)
                cell.bind("<Button-1>", lambda e, dd=d: self._pick(dd))

                def _enter(_e, w=cell):
                    if w.cget("bg") != c("accent"):
                        w.configure(bg=c("hover"))

                def _leave(_e, w=cell, b=bg):
                    w.configure(bg=b)
                cell.bind("<Enter>", _enter)
                cell.bind("<Leave>", _leave)

    def _pick(self, d):
        try:
            self.on_pick(d)
        finally:
            self.close()


def _date_field(parent, theme, var, imgs):
    """エントリ＋カレンダーアイコンの行を作って返す。"""
    import tkinter as tk
    from tkinter import ttk
    c = theme.c
    row = ttk.Frame(parent, style="Card.TFrame")
    ent = ttk.Entry(row, textvariable=var, width=13, font=(FAM, 13))
    ent.pack(side="left")
    ph = icons.tk_icon("calendar", 22, c("accent"))
    imgs.append(ph)
    btn = tk.Label(row, image=ph, bg=c("surface"), cursor="hand2")
    btn.pack(side="left", padx=(6, 0))

    def open_cal(_e=None):
        cur = parse_flexible_date(var.get()) or date.today()
        _Calendar(row.winfo_toplevel(), theme, btn, cur,
                  lambda d: var.set(d.isoformat()))
    btn.bind("<Button-1>", open_cal)
    return row


# ---------------------------------------------------------------------------
# 通知
# ---------------------------------------------------------------------------
def info(parent, theme, title, message):
    import tkinter as tk
    from tkinter import ttk
    win, card, body = _shell(parent, theme, title, "doc", "green")
    ttk.Label(body, text=message, style="Card.TLabel",
              wraplength=380, justify="left").pack(anchor="w")
    bar = ttk.Frame(card, style="Card.TFrame")
    bar.pack(fill="x", pady=(16, 0))
    ttk.Button(bar, text="OK", style="Accent.TButton",
               command=win.destroy).pack(side="right")
    win.bind("<Return>", lambda e: win.destroy())
    win.bind("<Escape>", lambda e: win.destroy())
    _modal(win)


# ---------------------------------------------------------------------------
# 日付入力
# ---------------------------------------------------------------------------
_DATE_HINT = "形式: 20260626 / 260626 / 2026/06/26 / 26/06/26 / 2026-06-26"


def ask_date(parent, theme, title="日付を選択", initial=None):
    import tkinter as tk
    from tkinter import ttk
    initial = initial or date.today().isoformat()
    state = {"value": None}
    win, card, body = _shell(parent, theme, title, "calendar", "blue")
    ttk.Label(body, text="表示する日付", style="CardMuted.TLabel").pack(anchor="w")
    var = tk.StringVar(value=initial)
    _date_field(body, theme, var, win._imgs).pack(anchor="w", pady=(4, 2))
    err = ttk.Label(body, text=_DATE_HINT, style="CardMuted.TLabel")
    err.pack(anchor="w", pady=(6, 0))

    def ok():
        d = parse_flexible_date(var.get())
        if not d:
            err.configure(text="日付を認識できません。" + _DATE_HINT)
            return
        state["value"] = d.isoformat()
        win.destroy()

    bar = ttk.Frame(card, style="Card.TFrame")
    bar.pack(fill="x", pady=(16, 0))
    ttk.Button(bar, text="表示", style="Accent.TButton",
               command=ok).pack(side="right", padx=(8, 0))
    ttk.Button(bar, text="キャンセル", command=win.destroy).pack(side="right")
    win.bind("<Return>", lambda e: ok())
    win.bind("<Escape>", lambda e: win.destroy())
    _modal(win)
    return state["value"]


# ---------------------------------------------------------------------------
# 期間入力
# ---------------------------------------------------------------------------
class Progress:
    """不確定プログレスバー付きの「処理中」表示(処理はバックグラウンドで実行)。"""

    def __init__(self, parent, theme, title="処理中",
                 message="しばらくお待ちください…"):
        import tkinter as tk
        from tkinter import ttk
        c = theme.c
        self.win, card, body = _shell(parent, theme, title, "clock", "blue")
        ttk.Label(body, text=message, style="Card.TLabel",
                  wraplength=360, justify="left").pack(anchor="w", pady=(0, 12))
        # テーマ配色のプログレスバー
        try:
            st = ttk.Style(self.win)
            st.configure("AT.Horizontal.TProgressbar",
                         troughcolor=c("track"), background=c("accent"),
                         bordercolor=c("track"), lightcolor=c("accent"),
                         darkcolor=c("accent"))
            style = "AT.Horizontal.TProgressbar"
        except Exception:
            style = "Horizontal.TProgressbar"
        self.bar = ttk.Progressbar(body, mode="indeterminate", length=320,
                                   style=style)
        self.bar.pack(fill="x")
        self.bar.start(12)
        self.win.protocol("WM_DELETE_WINDOW", lambda: None)  # 閉じる無効
        _center(self.win)
        try:
            self.win.deiconify()
            self.win.lift()
            self.win.update_idletasks()
            self.win.grab_set()
        except Exception:
            pass
        self.win.update_idletasks()

    def close(self):
        try:
            self.bar.stop()
        except Exception:
            pass
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass


def ask_period(parent, theme, title="期間を選択"):
    import tkinter as tk
    from tkinter import ttk
    state = {"value": None}
    win, card, body = _shell(parent, theme, title, "calendar", "amber")
    start_init = (date.today() - timedelta(days=30)).isoformat()
    end_init = date.today().isoformat()

    r1 = ttk.Frame(body, style="Card.TFrame")
    r1.pack(fill="x", pady=4)
    ttk.Label(r1, text="開始日", style="Card.TLabel", width=6).pack(side="left")
    sv = tk.StringVar(value=start_init)
    _date_field(r1, theme, sv, win._imgs).pack(side="left")
    r2 = ttk.Frame(body, style="Card.TFrame")
    r2.pack(fill="x", pady=4)
    ttk.Label(r2, text="終了日", style="Card.TLabel", width=6).pack(side="left")
    ev = tk.StringVar(value=end_init)
    _date_field(r2, theme, ev, win._imgs).pack(side="left")
    err = ttk.Label(body, text=_DATE_HINT, style="CardMuted.TLabel")
    err.pack(anchor="w", pady=(6, 0))

    def ok():
        sd = parse_flexible_date(sv.get())
        ed = parse_flexible_date(ev.get())
        if not sd or not ed:
            err.configure(text="日付を認識できません。" + _DATE_HINT)
            return
        if sd > ed:
            sd, ed = ed, sd        # 開始>終了なら自動で入れ替え
        state["value"] = (sd.isoformat(), ed.isoformat())
        win.destroy()

    bar = ttk.Frame(card, style="Card.TFrame")
    bar.pack(fill="x", pady=(16, 0))
    ttk.Button(bar, text="出力", style="Accent.TButton",
               command=ok).pack(side="right", padx=(8, 0))
    ttk.Button(bar, text="キャンセル", command=win.destroy).pack(side="right")
    win.bind("<Return>", lambda e: ok())
    win.bind("<Escape>", lambda e: win.destroy())
    _modal(win)
    return state["value"]
