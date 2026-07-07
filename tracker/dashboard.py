"""トレイ常駐 UI と各種ウィンドウ(個人ダッシュボード / チームビューア / 設定).

- pystray でタスクトレイに常駐。
- tkinter + matplotlib(FigureCanvasTkAgg)でポップアップ表示。
- グラフは matplotlib、クリック操作は tkinter ウィジェットで実現。

GUI(tkinter)はメインスレッドで動かす必要があるため、トレイメニューからの
「開く」要求は queue 経由でメインスレッドの tk ループに渡す。
"""

from __future__ import annotations

import queue
import threading
from datetime import date, timedelta

from . import config, startup, sync, team as team_mod
from . import theme as theme_mod
from . import dialogs
from .util import (setup_japanese_font, fmt_hms, CATEGORY_COLORS, color_for_index)
from .classifier import aggregate_directories
from .popup import Launcher

FAM = "Yu Gothic UI"


def _short_app(name: str, n: int = 16) -> str:
    return name if len(name) <= n else name[: n - 1] + "…"


def _round_bar(cv, x1, y1, x2, y2, r, fill):
    """Canvas に角丸の塗りバーを描き、アイテム ID を返す(枠なし)。"""
    if x2 - x1 < 2 * r:
        r = max(0, (x2 - x1) / 2)
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
           x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, fill=fill, outline=fill)


# ---------------------------------------------------------------------------
# トレイアプリ本体
# ---------------------------------------------------------------------------
class TrayApp:
    def __init__(self, db, cfg, monitor):
        self.db = db
        self.cfg = cfg
        self.monitor = monitor
        self.theme = theme_mod.Theme(cfg.get("theme", "system"))
        self._ui_queue: queue.Queue = queue.Queue()
        self._root = None
        self._icon = None
        self._quit = threading.Event()

    # -- 起動 -----------------------------------------------------------
    def run(self):
        setup_japanese_font()
        import tkinter as tk
        self._root = tk.Tk()
        self._root.withdraw()                 # ルートは隠す(トレイ常駐)
        self.theme.apply_ttk(self._root)
        self.theme.apply_matplotlib()
        self._start_tray()
        self._poll_ui_queue()
        self._root.mainloop()

    def _refresh_theme(self):
        """設定値に基づきテーマを再解決して適用(system 追従の反映用)。"""
        self.theme.set_mode(self.cfg.get("theme", "system"))
        self.theme.apply_ttk(self._root)
        self.theme.apply_matplotlib()

    def _start_tray(self):
        import pystray
        from pystray import MenuItem as Item, Menu
        image = _make_icon()

        menu = Menu(
            Item("開く", lambda: self._enqueue("launcher"), default=True),
            Item("本日のダッシュボード", lambda: self._enqueue("dashboard_today")),
            Item("日付を選んで表示", lambda: self._enqueue("dashboard_pick")),
            Item("チーム集計を表示", lambda: self._enqueue("team")),
            Menu.SEPARATOR,
            Item("PDFレポート出力(個人)", lambda: self._enqueue("report_personal")),
            Item("PDFレポート出力(チーム)", lambda: self._enqueue("report_team")),
            Menu.SEPARATOR,
            Item("今すぐ共有エクスポート", lambda: self._enqueue("export_now"),
                 enabled=lambda i: self.cfg.get("share", {}).get("enabled", False)),
            Item("設定", lambda: self._enqueue("settings")),
            Menu.SEPARATOR,
            Item("終了", lambda: self._enqueue("quit")),
        )
        self._icon = pystray.Icon("ActivityTracker", image, "ActivityTracker", menu)
        threading.Thread(target=self._icon.run, daemon=True).start()

    # -- スレッド間連携 -------------------------------------------------
    def _enqueue(self, cmd):
        self._ui_queue.put(cmd)

    def _poll_ui_queue(self):
        try:
            while True:
                cmd = self._ui_queue.get_nowait()
                try:
                    self._handle(cmd)
                except Exception as e:
                    from .util import log_error
                    log_error(f"_handle {cmd}")
                    try:
                        _info(self._root, self.theme, "エラー",
                              f"処理に失敗しました:\n{e}")
                    except Exception:
                        pass
        except queue.Empty:
            pass
        if not self._quit.is_set():
            self._root.after(200, self._poll_ui_queue)

    def _handle(self, cmd):
        # タプルは (コマンド名, 引数)。日付付きダッシュボード等で使用。
        arg = None
        if isinstance(cmd, tuple):
            cmd, arg = cmd[0], (cmd[1] if len(cmd) > 1 else None)
        if cmd == "launcher":
            self._refresh_theme()
            Launcher(self._root, self.theme, self.cfg, self.db, self)
        elif cmd == "dashboard_day":
            IndividualDashboard(self._root, self.theme, self.db, self.cfg,
                                arg or date.today().isoformat())
        elif cmd == "dashboard_today":
            IndividualDashboard(self._root, self.theme, self.db, self.cfg,
                                date.today().isoformat())
        elif cmd == "dashboard_pick":
            d = _ask_date(self._root, self.theme)
            if d:
                IndividualDashboard(self._root, self.theme, self.db, self.cfg, d)
        elif cmd == "team":
            TeamViewer(self._root, self.theme, self.cfg)
        elif cmd == "report_personal":
            self._export_personal_report()
        elif cmd == "report_team":
            self._export_team_report()
        elif cmd == "export_now":
            path = sync.export_to_share(self.db, self.cfg)
            _info(self._root, self.theme, "共有エクスポート",
                  f"書き出しました:\n{path}" if path
                  else "共有設定が無効、またはエクスポート先未設定です。")
        elif cmd == "settings":
            SettingsDialog(self._root, self.theme, self.cfg, self.db, self._refresh_theme)
        elif cmd == "quit":
            self._do_quit()

    # -- レポート --------------------------------------------------------
    def _run_with_progress(self, title, work, ok_msg):
        """work() をバックグラウンドで実行し、進捗ダイアログを表示。
        完了後にメインスレッドで結果を通知する(UI を固めない)。"""
        import threading
        prog = dialogs.Progress(self._root, self.theme, title,
                                "レポートを生成しています…\n(初回はフォント準備のため少し時間がかかります)")
        result = {}

        def worker():
            try:
                work()
                result["ok"] = True
            except Exception as e:
                result["err"] = str(e)
            self._root.after(0, finish)

        def finish():
            prog.close()
            if result.get("ok"):
                _info(self._root, self.theme, "PDF出力", ok_msg)
            else:
                _info(self._root, self.theme, "PDF出力エラー",
                      result.get("err", "不明なエラー"))

        threading.Thread(target=worker, daemon=True).start()

    def _export_personal_report(self):
        rng = _ask_period(self._root, self.theme, "個人レポート期間")
        if not rng:
            return
        start, end = rng
        from . import report
        out = _save_path(self._root, f"activity_personal_{start}_{end}.pdf")
        if not out:
            return
        self._run_with_progress(
            "個人レポート生成中",
            lambda: report.export_period_report(self.db, self.cfg, start, end, out),
            f"出力しました:\n{out}")

    def _export_team_report(self):
        share_dir = self.cfg.get("share", {}).get("export_dir", "")
        users = team_mod.load_team(share_dir)
        if not users:
            _info(self._root, self.theme, "チームレポート",
                  "共有フォルダにデータが見つかりません。設定の共有エクスポート先を確認してください。")
            return
        rng = _ask_period(self._root, self.theme, "チームレポート期間")
        if not rng:
            return
        start, end = rng
        from . import report
        out = _save_path(self._root, f"activity_team_{start}_{end}.pdf")
        if not out:
            return
        self._run_with_progress(
            "チームレポート生成中",
            lambda: report.export_team_report(users, start, end, out),
            f"出力しました:\n{out}")

    def _do_quit(self):
        self._quit.set()
        try:
            self.monitor.stop()
        except Exception:
            pass
        try:
            if self._icon:
                self._icon.stop()
        except Exception:
            pass
        try:
            self._root.quit()
            self._root.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 個人ダッシュボード
# ---------------------------------------------------------------------------
class IndividualDashboard:
    def __init__(self, master, theme, db, cfg, day: str):
        import tkinter as tk
        from tkinter import ttk
        self.theme = theme
        self.db = db
        self.cfg = cfg
        self.day = day
        self.win = tk.Toplevel(master)
        self.win.title("稼働ダッシュボード(個人)")
        self.win.geometry("1200x840")
        self.win.configure(bg=theme.c("window"))

        # 上部: 日付ナビ
        top = ttk.Frame(self.win, padding=8)
        top.pack(fill="x")
        ttk.Button(top, text="◀ 前日", command=lambda: self._shift(-1)).pack(side="left")
        self.date_lbl = ttk.Label(top, text="", font=("", 13, "bold"))
        self.date_lbl.pack(side="left", padx=12)
        ttk.Button(top, text="翌日 ▶", command=lambda: self._shift(1)).pack(side="left")
        ttk.Button(top, text="今日", command=lambda: self._goto(date.today().isoformat())
                   ).pack(side="left", padx=8)
        self.total_lbl = ttk.Label(top, text="")
        self.total_lbl.pack(side="right")

        # 中央: 左=グラフ / 右=操作パネル
        body = ttk.Frame(self.win)
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True, padx=(10, 4), pady=8)

        tl_card = ttk.Frame(left, style="Card.TFrame", padding=14)
        tl_card.pack(fill="x", pady=(0, 10))
        ttk.Label(tl_card, text="24時間タイムライン", style="H2.TLabel"
                  ).pack(anchor="w", pady=(0, 8))
        self.tl_canvas = tk.Canvas(tl_card, bg=theme.c("surface"),
                                   highlightthickness=0, height=234)
        self.tl_canvas.pack(fill="x")
        self.tl_canvas.bind("<Configure>", self._draw_timeline)

        bar_card = ttk.Frame(left, style="Card.TFrame", padding=14)
        bar_card.pack(fill="both", expand=True)
        ttk.Label(bar_card, text="アプリ別 稼働時間(バーをクリックで内訳)",
                  style="H2.TLabel").pack(anchor="w", pady=(0, 8))
        bar_wrap = ttk.Frame(bar_card, style="Card.TFrame")
        bar_wrap.pack(fill="both", expand=True)
        self.bar_canvas = tk.Canvas(bar_wrap, bg=theme.c("surface"),
                                    highlightthickness=0)
        vsb = ttk.Scrollbar(bar_wrap, orient="vertical",
                            command=self.bar_canvas.yview)
        self.bar_canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.bar_canvas.pack(side="left", fill="both", expand=True)
        self.bar_canvas.bind("<Configure>", self._draw_bars)
        self.bar_canvas.bind("<MouseWheel>", lambda e: self.bar_canvas.yview_scroll(
            int(-e.delta / 120), "units"))

        right = ttk.Frame(body, padding=8, width=360)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        ttk.Label(right, text="内訳(選択アプリのサブカテゴリ)",
                  font=("", 10, "bold")).pack(anchor="w")
        self.detail = ttk.Treeview(right, columns=("t",), show="tree headings",
                                   height=14)
        self.detail.heading("#0", text="項目")
        self.detail.heading("t", text="稼働")
        self.detail.column("#0", width=230)
        self.detail.column("t", width=90, anchor="e")
        self.detail.pack(fill="both", expand=True, pady=2)

        ttk.Label(right, text="起動中アプリ(バックグラウンド含む)",
                  font=("", 10, "bold")).pack(anchor="w", pady=(8, 0))
        self.presence = ttk.Treeview(right, columns=("bg", "act"),
                                     show="tree headings", height=8)
        self.presence.heading("#0", text="アプリ")
        self.presence.heading("bg", text="起動")
        self.presence.heading("act", text="うちアクティブ")
        self.presence.column("#0", width=150)
        self.presence.column("bg", width=80, anchor="e")
        self.presence.column("act", width=100, anchor="e")
        self.presence.pack(fill="both", expand=True, pady=2)

        self._selected_app = None
        self.refresh()

    def _shift(self, delta):
        d = date.fromisoformat(self.day) + timedelta(days=delta)
        self._goto(d.isoformat())

    def _goto(self, day):
        self.day = day
        self.refresh()

    def refresh(self):
        self.date_lbl.config(text=self.day)
        rows = self.db.sessions_for_day(self.day)
        total = sum(r["duration"] for r in rows)
        self.total_lbl.config(text=f"総稼働: {fmt_hms(total)}")
        active_map = {app: sec for app, sec in self.db.app_totals(self.day, self.day)}
        # 選択中アプリが当日に無ければ解除
        if self._selected_app not in active_map:
            self._selected_app = None
            for i in self.detail.get_children():
                self.detail.delete(i)
        else:
            self._show_breakdown(self._selected_app)
        self._draw_charts()
        # 起動中アプリ(バックグラウンド含む)。起動時間とうちアクティブ時間を並記。
        for i in self.presence.get_children():
            self.presence.delete(i)
        for app, cat, sec in self.db.presence_for_day(self.day):
            act = active_map.get(app, 0.0)
            self.presence.insert("", "end", text=app,
                                 values=(fmt_hms(sec), fmt_hms(act) if act else "—"))

    def _draw_charts(self):
        self._draw_timeline()
        self._draw_bars()

    def _draw_timeline(self, _evt=None):
        """24時間タイムライン(上位8アプリ・角丸カラーセグメント)をネイティブ描画。"""
        cv = self.tl_canvas
        c = self.theme.c
        cv.delete("all")
        self._hide_tip()
        W = cv.winfo_width()
        if W < 50:
            W = 820
        rows = self.db.sessions_for_day(self.day)
        totals = self.db.app_totals(self.day, self.day)[:8]
        if not totals:
            cv.create_text(12, 22, anchor="w", text="この日のデータはありません",
                           fill=c("text_secondary"), font=(FAM, 12))
            return
        label_w = 140
        left = label_w + 12
        right = W - 12
        rowh = 26
        n = len(totals)
        grid_bottom = n * rowh
        day_start = _day_start_epoch(self.day)
        # 時間グリッド + 目盛
        for h in range(0, 25, 4):
            x = left + (right - left) * h / 24
            cv.create_line(x, 2, x, grid_bottom, fill=c("separator"))
            cv.create_text(x, grid_bottom + 12, text=f"{h}時",
                           fill=c("text_tertiary"), font=(FAM, 9))
        for i, (app, _) in enumerate(totals):
            y = i * rowh + rowh / 2
            cv.create_text(label_w, y, anchor="e", text=_short_app(app, 16),
                           fill=c("text"), font=(FAM, 11))
            for r in rows:
                if r["app"] != app:
                    continue
                x = left + (right - left) * ((r["start_ts"] - day_start) / 86400.0)
                w = (right - left) * (r["duration"] / 86400.0)
                sid = _round_bar(cv, x, y - 7, x + max(2.0, w), y + 7, 3,
                                 self.theme.category_color(r["category"]))
                import time as _t
                sub = r["subcategory"] or "(サブカテゴリなし)"
                rng = (f"{_t.strftime('%H:%M', _t.localtime(r['start_ts']))}"
                       f"-{_t.strftime('%H:%M', _t.localtime(r['end_ts']))}")
                tip = f"{app}  ▸  {sub}\n{rng}  ({fmt_hms(r['duration'])})"
                cv.tag_bind(sid, "<Enter>", lambda e, t=tip: self._show_tip(e, t))
                cv.tag_bind(sid, "<Motion>", self._move_tip)
                cv.tag_bind(sid, "<Leave>", lambda e: self._hide_tip())

    def _draw_bars(self, _evt=None):
        """アプリ別 稼働時間(全アプリ・角丸カラーバー)。行クリックで内訳表示。"""
        cv = self.bar_canvas
        c = self.theme.c
        cv.delete("all")
        self._hide_tip()
        W = cv.winfo_width()
        if W < 50:
            W = 820
        totals = self.db.app_totals(self.day, self.day)        # 全アプリ
        if not totals:
            cv.configure(scrollregion=(0, 0, W, 40))
            cv.create_text(12, 22, anchor="w", text="この日のデータはありません",
                           fill=c("text_secondary"), font=(FAM, 12))
            return
        label_w = 150
        left = label_w + 12
        valw = 78
        right = W - valw
        rowh = 32
        maxv = max(v for _, v in totals) or 1
        total_h = len(totals) * rowh + 8
        cv.configure(scrollregion=(0, 0, W, total_h))
        for i, (app, sec) in enumerate(totals):
            top = i * rowh
            y = top + rowh / 2 + 2
            rtag = f"row{i}"
            sel = (app == self._selected_app)
            rowbg = c("hover") if sel else c("surface")
            cv.create_rectangle(0, top, W, top + rowh, fill=rowbg, outline="",
                                tags=rtag)
            cv.create_text(label_w, y, anchor="e", text=_short_app(app, 18),
                           fill=c("text"), font=(FAM, 11), tags=rtag)
            cv.addtag_withtag(rtag, _round_bar(cv, left, y - 9, right, y + 9, 9,
                                               c("track")))
            bw = (right - left) * (sec / maxv)
            segs = self._sub_segments(app, sec)
            x = left
            multi = len(segs) > 1
            for j, (sname, ssec) in enumerate(segs):
                w = bw * (ssec / (sec or 1))
                if w <= 0:
                    continue
                col = (color_for_index(j) if multi
                       else self.theme.category_color(self._cat(app)))
                sid = _round_bar(cv, x, y - 9, x + max(4.0, w - 2), y + 9, 9, col)
                cv.addtag_withtag(rtag, sid)
                tip = f"{app}  ▸  {sname}\n稼働 {fmt_hms(ssec)}"
                cv.tag_bind(sid, "<Enter>", lambda e, t=tip: self._show_tip(e, t))
                cv.tag_bind(sid, "<Motion>", self._move_tip)
                cv.tag_bind(sid, "<Leave>", lambda e: self._hide_tip())
                x += w
            cv.create_text(left + max(18.0, bw) + 8, y, anchor="w",
                           text=fmt_hms(sec), fill=c("text_secondary"),
                           font=(FAM, 11), tags=rtag)
            cv.tag_bind(rtag, "<Button-1>",
                        lambda e, a=app: self._show_breakdown(a))

    def _sub_segments(self, app, sec):
        """アプリのサブカテゴリ別 (名前, 秒) を返す。creative はディレクトリ集約。"""
        cat = self._cat(app)
        if cat == "creative":
            paths = self.db.paths_for_app(app, self.day, self.day)
            nodes = aggregate_directories(paths)
            # 末端(最も深い)ディレクトリ単位で配分(file_count==枝数の葉)
            subs = [(_leaf(n.path), n.seconds) for n in nodes if n.depth >= 1]
            if not subs:
                subs = [(_leaf(n.path), n.seconds) for n in nodes]
        else:
            subs = list(self.db.subcategory_totals(app, self.day, self.day))
        subs = [(n, s) for n, s in subs if s > 0]
        covered = sum(s for _, s in subs)
        if covered < sec - 1:
            subs.append(("(サブカテゴリなし)", sec - covered))
        if not subs:
            subs = [("(その他)", sec)]
        subs.sort(key=lambda kv: kv[1], reverse=True)
        return subs

    # -- ツールチップ ----------------------------------------------------
    def _ensure_tip(self):
        import tkinter as tk
        if getattr(self, "_tip", None) is not None and self._tip.winfo_exists():
            return
        c = self.theme.c
        self._tip = tk.Toplevel(self.win)
        self._tip.overrideredirect(True)
        self._tip.attributes("-topmost", True)
        self._tip.configure(bg=c("border"))
        self._tiplbl = tk.Label(self._tip, justify="left", bg=c("elevated"),
                                fg=c("text"), font=(FAM, 10), padx=10, pady=7)
        self._tiplbl.pack(padx=1, pady=1)
        self._tip.withdraw()

    def _show_tip(self, e, text):
        self._ensure_tip()
        self._tiplbl.configure(text=text)
        self._tip.deiconify()
        self._move_tip(e)

    def _move_tip(self, e):
        tip = getattr(self, "_tip", None)
        if tip is not None and tip.winfo_exists():
            tip.geometry(f"+{e.x_root + 16}+{e.y_root + 14}")

    def _hide_tip(self, *_):
        tip = getattr(self, "_tip", None)
        if tip is not None:
            try:
                tip.withdraw()
            except Exception:
                pass

    def _cat(self, app):
        for r in self.db.sessions_for_day(self.day):
            if r["app"] == app:
                return r["category"]
        return "other"

    def _show_breakdown(self, app):
        """選択アプリのサブカテゴリ内訳を右パネルに表示し、選択行をハイライト。"""
        self._selected_app = app
        for i in self.detail.get_children():
            self.detail.delete(i)
        cat = self._cat(app)
        if cat == "creative":
            paths = self.db.paths_for_app(app, self.day, self.day)
            nodes = aggregate_directories(paths)
            if nodes:
                for n in nodes:
                    self.detail.insert("", "end",
                                       text="   " * n.depth + _leaf(n.path),
                                       values=(fmt_hms(n.seconds),))
            else:
                # フルパスが無い場合はサブカテゴリ(フォルダ名)で表示
                for sub, sec in self.db.subcategory_totals(app, self.day, self.day):
                    self.detail.insert("", "end", text=sub, values=(fmt_hms(sec),))
        else:
            subs = self.db.subcategory_totals(app, self.day, self.day)
            if subs:
                for sub, sec in subs:
                    self.detail.insert("", "end", text=sub, values=(fmt_hms(sec),))
            else:
                self.detail.insert("", "end", text="(サブカテゴリなし)",
                                   values=("",))
        try:
            self._draw_bars()      # 選択ハイライト反映
        except Exception:
            pass


# ---------------------------------------------------------------------------
# チームビューア
# ---------------------------------------------------------------------------
class TeamViewer:
    def __init__(self, master, theme, cfg):
        import tkinter as tk
        from tkinter import ttk
        self.theme = theme
        self.master = master
        self.cfg = cfg
        self.share_dir = cfg.get("share", {}).get("export_dir", "")
        self.users = team_mod.load_team(self.share_dir)

        self.win = tk.Toplevel(master)
        self.win.title("チーム集計")
        self.win.geometry("1180x760")
        self.win.configure(bg=theme.c("window"))

        top = ttk.Frame(self.win, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="期間").pack(side="left")
        self.start_var = tk.StringVar(value=(date.today() - timedelta(days=30)).isoformat())
        self.end_var = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(top, textvariable=self.start_var, width=12).pack(side="left", padx=4)
        ttk.Label(top, text="〜").pack(side="left")
        ttk.Entry(top, textvariable=self.end_var, width=12).pack(side="left", padx=4)
        ttk.Button(top, text="更新", command=self.refresh).pack(side="left", padx=8)
        self.info_lbl = ttk.Label(top, text="")
        self.info_lbl.pack(side="right")

        nb = ttk.Notebook(self.win)
        nb.pack(fill="both", expand=True)

        # タブ1: ツール使用量
        self.tab_tools = ttk.Frame(nb)
        nb.add(self.tab_tools, text="ツール使用量")
        self._build_tools_tab()

        # タブ2: プロジェクト稼働率
        self.tab_proj = ttk.Frame(nb)
        nb.add(self.tab_proj, text="プロジェクト稼働率")
        self._build_proj_tab()

        # タブ3: 起動量(バックグラウンド含む)
        self.tab_presence = ttk.Frame(nb)
        nb.add(self.tab_presence, text="起動量(BG含む)")
        self._build_presence_tab()

        # タブ4: メンバー
        self.tab_member = ttk.Frame(nb)
        nb.add(self.tab_member, text="メンバー")
        self._build_member_tab()

        self.refresh()

    def _range(self):
        return self.start_var.get().strip(), self.end_var.get().strip()

    # -- タブ1: ツール ---------------------------------------------------
    def _build_tools_tab(self):
        from tkinter import ttk
        import tkinter as tk
        left = ttk.Frame(self.tab_tools, padding=8, width=380)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="アプリ(クリックで「誰が」表示)",
                  font=("", 10, "bold")).pack(anchor="w")
        self.tool_list = tk.Listbox(left, height=28)
        _style_listbox(self.tool_list, self.theme)
        self.tool_list.pack(fill="both", expand=True, pady=4)
        self.tool_list.bind("<<ListboxSelect>>", self._on_tool_select)
        self._tool_index = []

        right = ttk.Frame(self.tab_tools, padding=8)
        right.pack(side="right", fill="both", expand=True)
        self.tool_detail_lbl = ttk.Label(right, text="アプリを選択してください",
                                         font=("", 11, "bold"))
        self.tool_detail_lbl.pack(anchor="w")
        self.tool_user_tree = ttk.Treeview(right, columns=("t",),
                                           show="tree headings")
        self.tool_user_tree.heading("#0", text="メンバー")
        self.tool_user_tree.heading("t", text="稼働")
        self.tool_user_tree.column("t", width=110, anchor="e")
        self.tool_user_tree.pack(fill="both", expand=True, pady=4)
        self.tool_user_tree.bind("<Double-1>", self._drill_user_from_tool)

    def _on_tool_select(self, _evt):
        sel = self.tool_list.curselection()
        if not sel:
            return
        app = self._tool_index[sel[0]]
        start, end = self._range()
        self.tool_detail_lbl.config(text=f"{app} を使っているメンバー(ダブルクリックで個人へ)")
        for i in self.tool_user_tree.get_children():
            self.tool_user_tree.delete(i)
        for uname, sec in team_mod.app_usage_by_user(self.users, app, start, end):
            self.tool_user_tree.insert("", "end", text=uname, values=(fmt_hms(sec),))

    def _drill_user_from_tool(self, _evt):
        item = self.tool_user_tree.focus()
        if not item:
            return
        uname = self.tool_user_tree.item(item, "text")
        self._open_user(uname)

    # -- タブ2: プロジェクト --------------------------------------------
    def _build_proj_tab(self):
        from tkinter import ttk
        import tkinter as tk
        left = ttk.Frame(self.tab_proj, padding=8, width=480)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="プロジェクト(クリックで「誰が」表示)",
                  font=("", 10, "bold")).pack(anchor="w")
        self.proj_list = tk.Listbox(left, height=28)
        _style_listbox(self.proj_list, self.theme)
        self.proj_list.pack(fill="both", expand=True, pady=4)
        self.proj_list.bind("<<ListboxSelect>>", self._on_proj_select)
        self._proj_index = []

        right = ttk.Frame(self.tab_proj, padding=8)
        right.pack(side="right", fill="both", expand=True)
        self.proj_detail_lbl = ttk.Label(right, text="プロジェクトを選択してください",
                                         font=("", 11, "bold"))
        self.proj_detail_lbl.pack(anchor="w")
        self.proj_user_tree = ttk.Treeview(right, columns=("t",),
                                           show="tree headings")
        self.proj_user_tree.heading("#0", text="メンバー")
        self.proj_user_tree.heading("t", text="稼働")
        self.proj_user_tree.column("t", width=110, anchor="e")
        self.proj_user_tree.pack(fill="both", expand=True, pady=4)
        self.proj_user_tree.bind("<Double-1>", self._drill_user_from_proj)

    def _on_proj_select(self, _evt):
        sel = self.proj_list.curselection()
        if not sel:
            return
        proj = self._proj_index[sel[0]]
        start, end = self._range()
        self.proj_detail_lbl.config(text=f"{_leaf(proj)} のメンバー内訳(ダブルクリックで個人へ)")
        for i in self.proj_user_tree.get_children():
            self.proj_user_tree.delete(i)
        for uname, sec in team_mod.project_utilization_by_user(
                self.users, proj, start, end):
            self.proj_user_tree.insert("", "end", text=uname, values=(fmt_hms(sec),))

    def _drill_user_from_proj(self, _evt):
        item = self.proj_user_tree.focus()
        if not item:
            return
        self._open_user(self.proj_user_tree.item(item, "text"))

    # -- タブ3: 起動量(BG含む) ------------------------------------------
    def _build_presence_tab(self):
        from tkinter import ttk
        import tkinter as tk
        ttk.Label(self.tab_presence,
                  text="起動中(バックグラウンド含む)アプリの合計時間。アクティブ計測とは別軸。",
                  foreground="#5F6368", padding=6).pack(anchor="w")
        body = ttk.Frame(self.tab_presence)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, padding=8, width=380)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="アプリ(クリックで「誰が起動」表示)",
                  font=("", 10, "bold")).pack(anchor="w")
        self.pres_list = tk.Listbox(left, height=26)
        _style_listbox(self.pres_list, self.theme)
        self.pres_list.pack(fill="both", expand=True, pady=4)
        self.pres_list.bind("<<ListboxSelect>>", self._on_pres_select)
        self._pres_index = []

        right = ttk.Frame(body, padding=8)
        right.pack(side="right", fill="both", expand=True)
        self.pres_detail_lbl = ttk.Label(right, text="アプリを選択してください",
                                         font=("", 11, "bold"))
        self.pres_detail_lbl.pack(anchor="w")
        self.pres_user_tree = ttk.Treeview(right, columns=("t",),
                                           show="tree headings")
        self.pres_user_tree.heading("#0", text="メンバー")
        self.pres_user_tree.heading("t", text="起動時間")
        self.pres_user_tree.column("t", width=110, anchor="e")
        self.pres_user_tree.pack(fill="both", expand=True, pady=4)
        self.pres_user_tree.bind("<Double-1>", self._drill_user_from_pres)

    def _on_pres_select(self, _evt):
        sel = self.pres_list.curselection()
        if not sel:
            return
        app = self._pres_index[sel[0]]
        start, end = self._range()
        self.pres_detail_lbl.config(text=f"{app} を起動していたメンバー(ダブルクリックで個人へ)")
        for i in self.pres_user_tree.get_children():
            self.pres_user_tree.delete(i)
        for uname, sec in team_mod.presence_by_user(self.users, app, start, end):
            self.pres_user_tree.insert("", "end", text=uname, values=(fmt_hms(sec),))

    def _drill_user_from_pres(self, _evt):
        item = self.pres_user_tree.focus()
        if item:
            self._open_user(self.pres_user_tree.item(item, "text"))

    # -- タブ4: メンバー -------------------------------------------------
    def _build_member_tab(self):
        from tkinter import ttk
        import tkinter as tk
        ttk.Label(self.tab_member,
                  text="メンバー(ダブルクリックで個人集計へ)",
                  font=("", 10, "bold"), padding=8).pack(anchor="w")
        self.member_tree = ttk.Treeview(self.tab_member, columns=("g", "t"),
                                        show="tree headings")
        self.member_tree.heading("#0", text="メンバー")
        self.member_tree.heading("g", text="最終エクスポート")
        self.member_tree.heading("t", text="期間内総稼働")
        self.member_tree.column("g", width=180, anchor="center")
        self.member_tree.column("t", width=120, anchor="e")
        self.member_tree.pack(fill="both", expand=True, padx=8, pady=4)
        self.member_tree.bind("<Double-1>", self._drill_member)

    def _drill_member(self, _evt):
        item = self.member_tree.focus()
        if not item:
            return
        self._open_user(self.member_tree.item(item, "text"))

    def _open_user(self, uname):
        user = next((u for u in self.users if u.user_name == uname), None)
        if user:
            UserDetail(self.win, self.theme, user, *self._range())

    # -- 共通更新 --------------------------------------------------------
    def refresh(self):
        self.users = team_mod.load_team(self.share_dir)
        start, end = self._range()
        self.info_lbl.config(
            text=f"共有先: {self.share_dir or '(未設定)'}   メンバー {len(self.users)}名")

        self.tool_list.delete(0, "end")
        self._tool_index = []
        for app, sec in team_mod.team_app_totals(self.users, start, end):
            self.tool_list.insert("end", f"{app}  —  {fmt_hms(sec)}")
            self._tool_index.append(app)

        self.pres_list.delete(0, "end")
        self._pres_index = []
        for app, sec in team_mod.team_presence_totals(self.users, start, end):
            self.pres_list.insert("end", f"{app}  —  {fmt_hms(sec)}")
            self._pres_index.append(app)

        self.proj_list.delete(0, "end")
        self._proj_index = []
        for n in team_mod.project_utilization(self.users, start, end, top_levels=0):
            self.proj_list.insert("end", f"{_leaf(n.path)}  —  {fmt_hms(n.seconds)}")
            self._proj_index.append(n.path)

        for i in self.member_tree.get_children():
            self.member_tree.delete(i)
        for u in self.users:
            tot = sum(s for _, s in team_mod.user_app_totals(u, start, end))
            self.member_tree.insert("", "end", text=u.user_name,
                                    values=(u.generated_at_str, fmt_hms(tot)))


class UserDetail:
    """チームビューアから降りた個人集計(共有データベース)。"""

    def __init__(self, master, theme, user, start, end):
        import tkinter as tk
        from tkinter import ttk
        self.win = tk.Toplevel(master)
        self.win.title(f"個人集計: {user.user_name}")
        self.win.geometry("560x640")
        self.win.configure(bg=theme.c("window"))
        ttk.Label(self.win, text=f"{user.user_name}  ({start} 〜 {end})",
                  font=("", 12, "bold"), padding=8).pack(anchor="w")
        tree = ttk.Treeview(self.win, columns=("c", "t"), show="tree headings")
        tree.heading("#0", text="アプリ")
        tree.heading("c", text="カテゴリ")
        tree.heading("t", text="稼働")
        tree.column("c", width=130, anchor="center")
        tree.column("t", width=110, anchor="e")
        tree.pack(fill="both", expand=True, padx=8, pady=4)
        cat_of = {}
        for day, apps in user.days.items():
            for app, info in apps.items():
                cat_of[app] = info.get("category", "other")
        for app, sec in team_mod.user_app_totals(user, start, end):
            tree.insert("", "end", text=app,
                        values=(cat_of.get(app, "other"), fmt_hms(sec)))


# ---------------------------------------------------------------------------
# 設定ダイアログ
# ---------------------------------------------------------------------------
class SettingsDialog:
    def __init__(self, master, theme, cfg, db, on_theme_change=None):
        import tkinter as tk
        from tkinter import ttk, filedialog
        self.theme = theme
        self.on_theme_change = on_theme_change
        self.cfg = cfg
        self.db = db
        self.win = tk.Toplevel(master)
        self.win.title("設定")
        self.win.geometry("600x780")
        self.win.configure(bg=theme.c("window"))
        self._imgs = []
        from . import icons
        c = theme.c

        # ヘッダー
        header = ttk.Frame(self.win, padding=(16, 14, 16, 4))
        header.pack(fill="x")
        hp = icons.tk_chip("gear", 38, c("chip_purple"), c("chip_purple_bg"))
        self._imgs.append(hp)
        tk.Label(header, image=hp, bg=c("window")).pack(side="left")
        ttk.Label(header, text="設定", style="Title.TLabel").pack(side="left", padx=12)

        # 外観テーマ
        body = _settings_card(self.win, theme, "monitor", "blue", "外観テーマ", self._imgs)
        self.theme_var = tk.StringVar(value=cfg.get("theme", "system"))
        trow = ttk.Frame(body, style="Card.TFrame")
        trow.pack(fill="x")
        for val, label in [("system", "システムに合わせる"), ("light", "ライト"),
                           ("dark", "ダーク")]:
            ttk.Radiobutton(trow, text=label, value=val, variable=self.theme_var,
                            command=self._apply_theme).pack(side="left", padx=(0, 18))

        # 計測
        body = _settings_card(self.win, theme, "clock", "green", "計測", self._imgs)
        self.autostart_var = tk.BooleanVar(value=startup.is_enabled())
        ttk.Checkbutton(body, text="Windows ログオン時に自動起動する",
                        variable=self.autostart_var,
                        command=self._toggle_autostart).pack(anchor="w", pady=3)
        self.bg_var = tk.BooleanVar(value=cfg.get("track_background", True))
        ttk.Checkbutton(body, text="起動中アプリ(バックグラウンド含む)も計測する",
                        variable=self.bg_var).pack(anchor="w", pady=3)
        self.debug_var = tk.BooleanVar(value=cfg.get("debug_log_titles", False))
        ttk.Checkbutton(body, text="調整用: 生タイトルを titles_debug.log に記録する",
                        variable=self.debug_var).pack(anchor="w", pady=3)

        # チーム共有エクスポート
        share = cfg.setdefault("share", {})
        body = _settings_card(self.win, theme, "people", "amber",
                              "チーム共有エクスポート", self._imgs)
        self.share_enabled = tk.BooleanVar(value=share.get("enabled", False))
        ttk.Checkbutton(body, text="共有フォルダへ自動エクスポートする",
                        variable=self.share_enabled).pack(anchor="w", pady=3)
        frm = ttk.Frame(body, style="Card.TFrame")
        frm.pack(fill="x", pady=4)
        ttk.Label(frm, text="エクスポート先", style="Card.TLabel").pack(side="left")
        self.dir_var = tk.StringVar(value=share.get("export_dir", ""))
        ttk.Entry(frm, textvariable=self.dir_var, width=32).pack(side="left", padx=6)
        ttk.Button(frm, text="参照",
                   command=lambda: self.dir_var.set(
                       filedialog.askdirectory() or self.dir_var.get())
                   ).pack(side="left")
        f2 = ttk.Frame(body, style="Card.TFrame")
        f2.pack(fill="x", pady=4)
        ttk.Label(f2, text="表示名", style="Card.TLabel").pack(side="left")
        self.uname_var = tk.StringVar(value=share.get("user_name", ""))
        ttk.Entry(f2, textvariable=self.uname_var, width=16).pack(side="left", padx=6)
        ttk.Label(f2, text="ユーザーID", style="Card.TLabel").pack(side="left")
        self.uid_var = tk.StringVar(value=share.get("user_id", ""))
        ttk.Entry(f2, textvariable=self.uid_var, width=12).pack(side="left", padx=6)
        f3 = ttk.Frame(body, style="Card.TFrame")
        f3.pack(fill="x", pady=4)
        ttk.Label(f3, text="送信", style="Card.TLabel").pack(side="left")
        self.mode_var = tk.StringVar(value=share.get("export_mode", "interval"))
        ttk.Radiobutton(f3, text="一定間隔", variable=self.mode_var,
                        value="interval").pack(side="left", padx=(8, 2))
        self.interval_var = tk.StringVar(value=str(share.get("export_interval_min", 30)))
        ttk.Entry(f3, textvariable=self.interval_var, width=4).pack(side="left")
        ttk.Label(f3, text="分毎", style="Card.TLabel").pack(side="left", padx=(2, 14))
        ttk.Radiobutton(f3, text="毎日", variable=self.mode_var,
                        value="daily").pack(side="left", padx=(0, 2))
        self.time_var = tk.StringVar(value=share.get("export_time", "18:00"))
        ttk.Entry(f3, textvariable=self.time_var, width=6).pack(side="left")

        ttk.Label(self.win, style="Muted.TLabel",
                  text="※ 計測間隔・アイドル閾値・対応アプリの追加は "
                       "%APPDATA%\\ActivityTracker\\config.json を編集"
                  ).pack(anchor="w", padx=18, pady=(2, 0))

        btns = ttk.Frame(self.win, padding=(16, 14))
        btns.pack(fill="x", side="bottom")
        ttk.Button(btns, text="保存", style="Accent.TButton",
                   command=self._save).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="閉じる", command=self.win.destroy).pack(side="right")

    def _apply_theme(self):
        mode = self.theme_var.get()
        self.cfg["theme"] = mode
        config.save(self.cfg)
        if self.on_theme_change:
            self.on_theme_change()
        self.win.configure(bg=self.theme.c("window"))

    def _toggle_autostart(self):
        startup.set_enabled(self.autostart_var.get())
        self.cfg["autostart"] = self.autostart_var.get()
        config.save(self.cfg)

    def _save(self):
        share = self.cfg.setdefault("share", {})
        share["enabled"] = self.share_enabled.get()
        share["export_dir"] = self.dir_var.get().strip()
        share["user_name"] = self.uname_var.get().strip()
        share["user_id"] = self.uid_var.get().strip()
        share["export_mode"] = self.mode_var.get()
        try:
            share["export_interval_min"] = int(self.interval_var.get())
        except ValueError:
            pass
        share["export_time"] = self.time_var.get().strip()
        self.cfg["debug_log_titles"] = self.debug_var.get()
        self.cfg["track_background"] = self.bg_var.get()
        config.save(self.cfg)
        _info(self.win, self.theme, "設定", "保存しました。")
        self.win.destroy()


# ---------------------------------------------------------------------------
# 小物
# ---------------------------------------------------------------------------
def _make_icon():
    # トレイアイコン: アクセント色のロゴ(ライト/ダーク両タスクバーで視認可)
    from PIL import Image, ImageDraw
    from . import icons
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=(10, 132, 255, 255))
    glyph = icons.make_icon("logo", 64, "#FFFFFF")
    img.alpha_composite(glyph)
    return img


def _style_listbox(lb, theme):
    """tk.Listbox にテーマ配色を適用する。"""
    c = theme.c
    lb.configure(bg=c("surface"), fg=c("text"), borderwidth=0,
                 highlightthickness=0, selectbackground=c("accent_soft"),
                 selectforeground=c("text"), activestyle="none",
                 font=("Yu Gothic UI", 11))


def _settings_card(parent, theme, icon_name, chip, title, imgs):
    """設定用のカード(カラーチップ＋見出し)を作り、中身用フレームを返す。"""
    import tkinter as tk
    from tkinter import ttk
    from . import icons
    c = theme.c
    card = ttk.Frame(parent, style="Card.TFrame", padding=16)
    card.pack(fill="x", padx=16, pady=7)
    head = ttk.Frame(card, style="Card.TFrame")
    head.pack(fill="x", pady=(0, 10))
    ph = icons.tk_chip(icon_name, 34, c("chip_" + chip), c("chip_" + chip + "_bg"))
    imgs.append(ph)
    tk.Label(head, image=ph, bg=c("surface")).pack(side="left")
    ttk.Label(head, text=title, style="H2.TLabel").pack(side="left", padx=10)
    body = ttk.Frame(card, style="Card.TFrame")
    body.pack(fill="x")
    return body


def _leaf(path: str, keep: int = 2) -> str:
    parts = [p for p in path.replace("/", "\\").split("\\") if p]
    if len(parts) <= keep:
        return path
    return "…\\" + "\\".join(parts[-keep:])


def _day_start_epoch(day: str) -> float:
    import time
    d = date.fromisoformat(day)
    return time.mktime((d.year, d.month, d.day, 0, 0, 0, 0, 0, -1))


def _info(parent, theme, title, msg):
    dialogs.info(parent, theme, title, msg)


def _ask_date(parent, theme):
    return dialogs.ask_date(parent, theme)


def _ask_period(parent, theme, title):
    return dialogs.ask_period(parent, theme, title)


def _save_path(master, default_name):
    from tkinter import filedialog
    return filedialog.asksaveasfilename(
        parent=master, defaultextension=".pdf", initialfile=default_name,
        filetypes=[("PDF", "*.pdf")])
