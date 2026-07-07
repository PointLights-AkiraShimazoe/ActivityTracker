"""トレイから出る枠なし丸角ポップアップ(PC Manager 風ランチャー).

デザイン: Apple 的な余白・単一アクセント・フラットなカード。
overrideredirect + transparentcolor で角丸の枠なしウィンドウを実現し、
タスクトレイ付近(作業領域の右下)にアニメーション無しで表示する。
フォーカスを失うと自動的に閉じる。
"""

from __future__ import annotations

from datetime import date, timedelta

from . import icons
from .theme import TRANSPARENT_KEY
from .util import fmt_hms, color_for_index


FAM = "Yu Gothic UI"

# (icon, title, subtitle, command, chip-color-name)
CARD_DEFS = [
    ("chart",  "ダッシュボード", "今日の稼働を見る",      "dashboard_today",  "blue"),
    ("people", "チーム集計",     "全体の稼働を集計",      "team",             "green"),
    ("doc",    "レポート出力",   "期間PDFを書き出す",     "report_personal",  "amber"),
    ("gear",   "設定",           "テーマ・自動起動など",  "settings",         "purple"),
]


class Launcher:
    """トレイ用ポップアップ。controller に各コマンドを委譲する。"""

    W = 404
    H = 648

    def __init__(self, master, theme, cfg, db, controller):
        import tkinter as tk
        self.master = master
        self.theme = theme
        self.cfg = cfg
        self.db = db
        self.ctl = controller
        self._imgs = {}            # PhotoImage 保持(GC 防止)
        self._card_frames = []
        self.day = date.today().isoformat()

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=TRANSPARENT_KEY)
        try:
            self.win.wm_attributes("-transparentcolor", TRANSPARENT_KEY)
        except Exception:
            pass

        self.canvas = tk.Canvas(self.win, bg=TRANSPARENT_KEY, highlightthickness=0,
                                width=self.W, height=self.H)
        self.canvas.pack(fill="both", expand=True)

        self._win_h = self.H
        self._build()
        self._layout()
        self._round_corners_dwm()
        self.win.after(10, self._grab_focus)
        self.win.bind("<FocusOut>", self._on_focus_out)
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.bind_all("<MouseWheel>", self._on_wheel)

    # -- 構築 -----------------------------------------------------------
    def _icon(self, name, size, color, key=None):
        ph = icons.tk_icon(name, size, color)
        self._imgs[key or f"{name}{size}{color}"] = ph
        return ph

    def _chip(self, icon, chip, size=46, key=None):
        c = self.theme.c
        ph = icons.tk_chip(icon, size, c(f"chip_{chip}"), c(f"chip_{chip}_bg"))
        self._imgs[key or f"chip{icon}{chip}"] = ph
        return ph

    def _build(self):
        import tkinter as tk
        c = self.theme.c
        # スクロール可能な本体(角丸は DWM / OS 側で付与)
        self.canvas.configure(bg=c("surface"))
        body = tk.Frame(self.canvas, bg=c("surface"))
        self._body = body
        self._body_win = self.canvas.create_window(0, 0, anchor="nw",
                                                    window=body, width=self.W)
        pad = 20
        today = self.day

        # --- ヘッダー ---
        header = tk.Frame(body, bg=c("surface"))
        header.pack(fill="x", padx=pad, pady=(pad, 8))
        tk.Label(header, image=self._icon("logo", 26, c("accent")),
                 bg=c("surface")).pack(side="left")
        tk.Label(header, text="ActivityTracker", bg=c("surface"), fg=c("text"),
                 font=(FAM, 16, "bold")).pack(side="left", padx=9)
        close = tk.Label(header, image=self._icon("close", 18, c("text_secondary")),
                         bg=c("surface"), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.close())
        self._seg = _ThemeSegment(header, self.theme, self._on_theme_change,
                                  self._imgs)
        self._seg.frame.pack(side="right", padx=(0, 12))

        # --- 日付ナビ ---
        nav = tk.Frame(body, bg=c("surface"))
        nav.pack(fill="x", padx=pad, pady=(0, 4))
        prev = tk.Label(nav, text="◀", bg=c("surface"), fg=c("text"),
                        cursor="hand2", font=(FAM, 14))
        prev.pack(side="left")
        prev.bind("<Button-1>", lambda e: self._shift_day(-1))
        tk.Label(nav, text=self.day, bg=c("surface"), fg=c("text"),
                 font=(FAM, 13, "bold")).pack(side="left", padx=10)
        nxt = tk.Label(nav, text="▶", bg=c("surface"), fg=c("text"),
                       cursor="hand2", font=(FAM, 14))
        nxt.pack(side="left")
        nxt.bind("<Button-1>", lambda e: self._shift_day(1))
        tod = tk.Label(nav, text="今日 ⟳", bg=c("surface"), fg=c("accent"),
                       cursor="hand2", font=(FAM, 10))
        tod.pack(side="right")
        tod.bind("<Button-1>", lambda e: self._goto_today())

        # --- サマリー ---
        totals = self.db.app_totals(today, today)
        total_sec = sum(s for _, s in totals)
        top_app = totals[0][0] if totals else "—"
        try:
            running = len(self.db.presence_for_day(today))
        except Exception:
            running = 0
        summ = tk.Frame(body, bg=c("surface_alt"))
        summ.pack(fill="x", padx=pad, pady=(2, 10))
        inner = tk.Frame(summ, bg=c("surface_alt"))
        inner.pack(fill="x", padx=18, pady=16)
        tk.Label(inner, text="アクティブ稼働", bg=c("surface_alt"),
                 fg=c("text_secondary"), font=(FAM, 12)).pack(anchor="w")
        tk.Label(inner, text=fmt_hms(total_sec) if total_sec else "0m",
                 bg=c("surface_alt"), fg=c("text"),
                 font=(FAM, 36, "bold")).pack(anchor="w")
        tk.Label(inner, text=f"最多: {top_app}    起動中アプリ: {running}",
                 bg=c("surface_alt"), fg=c("text_secondary"),
                 font=(FAM, 11)).pack(anchor="w", pady=(2, 0))
        self._category_bar(inner, today)

        # --- アプリ別 稼働時間(ミニチャート) ---
        chead = tk.Frame(body, bg=c("surface"))
        chead.pack(fill="x", padx=pad, pady=(2, 2))
        tk.Label(chead, text="アプリ別 稼働時間", bg=c("surface"), fg=c("text"),
                 font=(FAM, 12, "bold")).pack(side="left")
        more = tk.Label(chead, text="すべて見る ↗", bg=c("surface"), fg=c("accent"),
                        cursor="hand2", font=(FAM, 10))
        more.pack(side="right")
        more.bind("<Button-1>", lambda e: self._run("dashboard_today"))
        self._mini_chart(body, today, pad)

        # --- アクションカード(2列・カラーチップ) ---
        grid = tk.Frame(body, bg=c("surface"))
        grid.pack(fill="both", expand=True, padx=pad - 5, pady=(8, 8))
        for i, (icon, title, subtitle, cmd, chip) in enumerate(CARD_DEFS):
            r, col = divmod(i, 2)
            self._action_card(grid, icon, title, subtitle, cmd, chip, r, col)
        grid.columnconfigure(0, weight=1, uniform="x")
        grid.columnconfigure(1, weight=1, uniform="x")

        # --- フッター ---
        footer = tk.Frame(body, bg=c("surface"))
        footer.pack(fill="x", padx=pad, pady=(0, pad))
        share_on = self.cfg.get("share", {}).get("enabled", False)
        tk.Label(footer,
                 text="共有エクスポート: 有効" if share_on else "共有エクスポート: 無効",
                 bg=c("surface"), fg=c("text_tertiary"),
                 font=(FAM, 10)).pack(side="left")
        if share_on:
            exp = tk.Label(footer, text="今すぐ共有 ↗", bg=c("surface"),
                           fg=c("accent"), cursor="hand2", font=(FAM, 10))
            exp.pack(side="right")
            exp.bind("<Button-1>", lambda e: self._run("export_now"))

    def _category_bar(self, parent, today):
        import tkinter as tk
        c = self.theme.c
        rows = self.db.sessions_for_day(today)
        cats = {}
        for r in rows:
            cats[r["category"]] = cats.get(r["category"], 0.0) + r["duration"]
        total = sum(cats.values())
        bar = tk.Frame(parent, bg=c("track"), height=8)
        bar.pack(fill="x", pady=(12, 0))
        bar.pack_propagate(False)
        if total <= 0:
            return
        offset = 0.0
        for cat in ("creative", "communication", "browser", "other"):
            v = cats.get(cat, 0.0)
            if v <= 0:
                continue
            frac = v / total
            tk.Frame(bar, bg=self.theme.category_color(cat)).place(
                relx=offset, relwidth=frac, relheight=1.0)
            offset += frac

    def _mini_chart(self, parent, today, pad):
        import tkinter as tk
        from tkinter import ttk
        c = self.theme.c
        totals = self.db.app_totals(today, today)          # 全アプリ
        cat_of = {}
        for r in self.db.sessions_for_day(today):
            cat_of.setdefault(r["app"], r["category"])
        rowh = 28
        visible = 6                                        # 見える行数(超過はスクロール)
        n = len(totals)

        wrap = tk.Frame(parent, bg=c("surface"))
        wrap.pack(fill="x", padx=pad)
        if not totals:
            cv = tk.Canvas(wrap, bg=c("surface"), highlightthickness=0, height=26)
            cv.pack(fill="x")
            cv.create_text(2, 14, anchor="w", text="この日のデータはありません",
                           fill=c("text_secondary"), font=(FAM, 11))
            return
        view_h = min(n, visible) * rowh
        cv = tk.Canvas(wrap, bg=c("surface"), highlightthickness=0, height=view_h)
        scrollable = n > visible
        sb_w = 0
        if scrollable:
            vsb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
            cv.configure(yscrollcommand=vsb.set)
            vsb.pack(side="right", fill="y")
            sb_w = 16
        cv.pack(side="left", fill="x", expand=True)

        maxv = max(v for _, v in totals) or 1
        label_w = 104
        right = self.W - 2 * pad - 56 - sb_w
        for i, (app, sec) in enumerate(totals):
            y = i * rowh + rowh / 2
            cv.create_text(label_w, y, anchor="e", text=_short_app(app),
                           fill=c("text"), font=(FAM, 11))
            x0 = label_w + 10
            _bar(cv, x0, y - 7, right, y + 7, 7, c("track"))
            bw = (right - x0) * (sec / maxv)
            # サブカテゴリ比率で色分け
            subs = [(nm, s) for nm, s in
                    self.db.subcategory_totals(app, today, today) if s > 0]
            covered = sum(s for _, s in subs)
            if covered < sec - 1:
                subs.append(("", sec - covered))
            if not subs:
                subs = [("", sec)]
            multi = len([s for s in subs if s[1] > 0]) > 1
            x = x0
            for j, (sname, ssec) in enumerate(subs):
                w = bw * (ssec / (sec or 1))
                if w <= 0:
                    continue
                col = (color_for_index(j) if multi
                       else self.theme.category_color(cat_of.get(app, "other")))
                _bar(cv, x, y - 7, x + max(4, w - 2), y + 7, 7, col)
                x += w
            cv.create_text(x0 + max(14, bw) + 8, y, anchor="w", text=fmt_hms(sec),
                           fill=c("text_secondary"), font=(FAM, 10))
        cv.configure(scrollregion=(0, 0, self.W, n * rowh))
        if scrollable:
            def _wheel(e, _cv=cv):
                _cv.yview_scroll(int(-e.delta / 120), "units")
                return "break"    # 外側(ポップアップ本体)へホイールを伝播させない
            cv.bind("<MouseWheel>", _wheel)

    def _action_card(self, parent, icon, title, subtitle, cmd, chip, row, col):
        import tkinter as tk
        c = self.theme.c
        card = tk.Frame(parent, bg=c("surface_alt"), cursor="hand2")
        card.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")
        inner = tk.Frame(card, bg=c("surface_alt"))
        inner.pack(fill="both", expand=True, padx=15, pady=14)
        ic = tk.Label(inner, image=self._chip(icon, chip, 46, key=f"card{icon}"),
                      bg=c("surface_alt"))
        ic.pack(anchor="w")
        t = tk.Label(inner, text=title, bg=c("surface_alt"), fg=c("text"),
                     font=(FAM, 14, "bold"))
        t.pack(anchor="w", pady=(10, 0))
        s = tk.Label(inner, text=subtitle, bg=c("surface_alt"),
                     fg=c("text_secondary"), font=(FAM, 11))
        s.pack(anchor="w")
        widgets = [card, inner, ic, t, s]

        def enter(_e):
            for w in widgets:
                w.configure(bg=c("hover"))

        def leave(_e):
            for w in widgets:
                w.configure(bg=c("surface_alt"))

        for w in widgets:
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Button-1>", lambda e: self._run(cmd))

    # -- 日付ナビ / 再描画 ----------------------------------------------
    def _rebuild(self):
        """本体を作り直して即時反映する(テーマ変更・日付切替で共用)。"""
        self.canvas.delete("all")
        for w in self.canvas.winfo_children():
            w.destroy()
        self._imgs.clear()
        self._build()
        self._layout()
        self._grab_focus()

    def _shift_day(self, delta):
        d = date.fromisoformat(self.day) + timedelta(days=delta)
        self.day = d.isoformat()
        self._rebuild()

    def _goto_today(self):
        self.day = date.today().isoformat()
        self._rebuild()

    # -- 動作 -----------------------------------------------------------
    def _run(self, cmd):
        # ポップアップを閉じ、コマンドはトレイと同じキュー経由で実行する。
        # (破棄直後の同一イベント内でモーダル/ネストイベントループへ入ると固まるため、
        #  _enqueue でメインのポーリングループ=別イベントサイクルに処理を委譲する)
        self.close()
        # ダッシュボード系は、ポップアップで表示中の日付を引き継いで開く
        if cmd == "dashboard_today":
            cmd = ("dashboard_day", self.day)
        try:
            self.ctl._enqueue(cmd)
        except Exception:
            from .util import log_error
            log_error(f"popup._run {cmd}")

    def _on_theme_change(self, mode):
        self.cfg["theme"] = mode
        from . import config
        config.save(self.cfg)
        self.theme.set_mode(mode)
        self.theme.apply_ttk(self.master)
        self.theme.apply_matplotlib()
        self._rebuild()

    def _layout(self):
        """本体の必要高さを測り、作業領域に収まるようウィンドウ高さをクランプ。
        収まらない分はスクロールで参照できる。"""
        self.win.update_idletasks()
        body_h = max(self._body.winfo_reqheight(), 1)
        l, t, r, b = _work_area(self.win)
        avail = (b - t) - 24
        win_h = min(self.H, body_h)
        win_h = min(win_h, max(240, avail))
        self._win_h = win_h
        self.canvas.configure(width=self.W, height=win_h,
                              scrollregion=(0, 0, self.W, body_h))
        self.canvas.itemconfig(self._body_win, width=self.W)
        x = r - self.W - 12
        y = b - win_h - 12
        self.win.geometry(f"{self.W}x{int(win_h)}+{int(x)}+{int(y)}")

    def _on_wheel(self, e):
        try:
            self.canvas.yview_scroll(int(-e.delta / 120), "units")
        except Exception:
            pass

    def _grab_focus(self):
        try:
            self.win.focus_force()
        except Exception:
            pass

    def _on_focus_out(self, _e):
        # 別ウィンドウ(ダッシュボード等)を開いた時の誤クローズを避けるため少し遅延
        self.win.after(120, self._maybe_close)

    def _maybe_close(self):
        try:
            if self.win.focus_displayof() is None:
                self.close()
        except Exception:
            self.close()

    def close(self):
        try:
            self.win.unbind_all("<MouseWheel>")
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def _round_corners_dwm(self):
        """Windows 11 のネイティブ角丸を適用(可能なら)。"""
        try:
            import ctypes
            self.win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id())
            if not hwnd:
                hwnd = self.win.winfo_id()
            DWMWA_WINDOW_CORNER_PREFERENCE = 33
            DWMWCP_ROUND = 2
            val = ctypes.c_int(DWMWCP_ROUND)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(val),
                ctypes.sizeof(val))
        except Exception:
            pass


class _ThemeSegment:
    """システム/ライト/ダーク を切り替える 3 連セグメント。"""

    def __init__(self, parent, theme, on_change, img_store):
        import tkinter as tk
        self.theme = theme
        self.on_change = on_change
        self._imgs = img_store
        c = theme.c
        self.frame = tk.Frame(parent, bg=c("surface"))
        self._btns = {}
        for mode, icon in [("system", "monitor"), ("light", "sun"), ("dark", "moon")]:
            active = (theme.mode == mode)
            col = c("accent") if active else c("text_tertiary")
            bg = c("accent_soft") if active else c("surface")
            ph = icons.tk_icon(icon, 15, col)
            self._imgs[f"seg{mode}"] = ph
            b = tk.Label(self.frame, image=ph, bg=bg, cursor="hand2",
                         padx=5, pady=3)
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, m=mode: self.on_change(m))
            self._btns[mode] = b


# ---------------------------------------------------------------------------
# 補助
# ---------------------------------------------------------------------------
def _round_rect(canvas, x1, y1, x2, y2, r, fill, outline):
    """Canvas に角丸長方形を描く(塗り + 細い枠)。"""
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    canvas.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=1)


def _bar(canvas, x1, y1, x2, y2, r, fill):
    """角丸の塗りバー(枠なし)。"""
    if x2 - x1 < 2 * r:
        r = max(0, (x2 - x1) / 2)
    _round_rect(canvas, x1, y1, x2, y2, r, fill=fill, outline=fill)


def _short_app(name: str, n: int = 12) -> str:
    return name if len(name) <= n else name[: n - 1] + "…"


def _work_area(win):
    """タスクバーを除く作業領域 (l, t, r, b) を返す。"""
    try:
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]
        SPI_GETWORKAREA = 0x0030
        r = RECT()
        ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0,
                                                   ctypes.byref(r), 0)
        if r.right > r.left and r.bottom > r.top:
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    return 0, 0, sw, sh - 48
