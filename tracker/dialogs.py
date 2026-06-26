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
    try:
        win.transient(parent)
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
        win.grab_set()
    except Exception:
        pass
    win.wait_window()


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
def ask_date(parent, theme, title="日付を選択", initial=None):
    import tkinter as tk
    from tkinter import ttk
    initial = initial or date.today().isoformat()
    state = {"value": None}
    win, card, body = _shell(parent, theme, title, "calendar", "blue")
    ttk.Label(body, text="表示する日付 (YYYY-MM-DD)",
              style="CardMuted.TLabel").pack(anchor="w")
    var = tk.StringVar(value=initial)
    ent = ttk.Entry(body, textvariable=var, width=18, font=(FAM, 13))
    ent.pack(anchor="w", pady=(4, 2))

    def ok():
        v = var.get().strip()
        if v:
            state["value"] = v
        win.destroy()

    bar = ttk.Frame(card, style="Card.TFrame")
    bar.pack(fill="x", pady=(16, 0))
    ttk.Button(bar, text="表示", style="Accent.TButton",
               command=ok).pack(side="right", padx=(8, 0))
    ttk.Button(bar, text="キャンセル", command=win.destroy).pack(side="right")
    win.bind("<Return>", lambda e: ok())
    win.bind("<Escape>", lambda e: win.destroy())
    ent.focus_set()
    _modal(win)
    return state["value"]


# ---------------------------------------------------------------------------
# 期間入力
# ---------------------------------------------------------------------------
def ask_period(parent, theme, title="期間を選択"):
    import tkinter as tk
    from tkinter import ttk
    state = {"value": None}
    win, card, body = _shell(parent, theme, title, "calendar", "amber")
    start_init = (date.today() - timedelta(days=30)).isoformat()
    end_init = date.today().isoformat()

    r1 = ttk.Frame(body, style="Card.TFrame")
    r1.pack(fill="x", pady=4)
    ttk.Label(r1, text="開始日", style="Card.TLabel", width=8).pack(side="left")
    sv = tk.StringVar(value=start_init)
    ttk.Entry(r1, textvariable=sv, width=16, font=(FAM, 13)).pack(side="left")
    r2 = ttk.Frame(body, style="Card.TFrame")
    r2.pack(fill="x", pady=4)
    ttk.Label(r2, text="終了日", style="Card.TLabel", width=8).pack(side="left")
    ev = tk.StringVar(value=end_init)
    ttk.Entry(r2, textvariable=ev, width=16, font=(FAM, 13)).pack(side="left")
    ttk.Label(body, text="形式: YYYY-MM-DD", style="CardMuted.TLabel").pack(
        anchor="w", pady=(6, 0))

    def ok():
        s, e = sv.get().strip(), ev.get().strip()
        if s and e:
            state["value"] = (s, e)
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
