"""アクティブウィンドウの計測(Windows 専用 / pywin32).

バックグラウンドスレッドで poll_interval 毎にフォアグラウンドウィンドウを取得し、
アプリ/サブカテゴリが変わった時点で直前セッションを DB に確定する。
無操作(アイドル)が閾値を超えた区間は計測しない。
"""

from __future__ import annotations

import threading
import time

try:
    import win32gui
    import win32process
    import win32api
    import psutil
    _WIN = True
except Exception:                       # 非 Windows / 依存未導入でも import は通す
    _WIN = False

import re

from .classifier import Classifier, Classification


def _fallback_name(process: str) -> str:
    """辞書に無いアプリ名を実行ファイル名から整形(例: 'foo.exe' -> 'Foo')。"""
    if not process:
        return "(不明)"
    name = re.sub(r"\.exe$", "", process)
    return name[:1].upper() + name[1:]


def get_idle_seconds() -> float:
    """最後の入力(キー/マウス)からの経過秒。"""
    if not _WIN:
        return 0.0
    last_input = win32api.GetLastInputInfo()
    now = win32api.GetTickCount()
    return max(0.0, (now - last_input) / 1000.0)


def get_active_window() -> tuple[str, str]:
    """(process_name_lower, window_title) を返す。取得失敗時は ('','')。"""
    if not _WIN:
        return "", ""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return "", ""
        title = win32gui.GetWindowText(hwnd) or ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return "", title
        try:
            proc = psutil.Process(pid)
            name = proc.name().lower()
        except Exception:
            name = ""
        return name, title
    except Exception:
        return "", ""


def get_open_processes(cfg: dict) -> set[str]:
    """現在「開いている」アプリの実行ファイル名集合を返す(バックグラウンド含む)。

    判定 = (可視ウィンドウを持つプロセス) ∪ (既知アプリでトレイ常駐中のプロセス)。
    可視ウィンドウ条件で一般 GUI アプリを拾い、トレイ最小化で可視ウィンドウを
    失う Slack/Chatwork/Zoom 等は既知アプリ名の起動チェックで補完する。
    """
    if not _WIN:
        return set()
    names: set[str] = set()

    # 1) 可視ウィンドウ(タイトルあり)を持つプロセス
    pids: set[int] = set()

    def _cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return
            if not win32gui.GetWindowText(hwnd):
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid:
                pids.add(pid)
        except Exception:
            pass

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass
    for pid in pids:
        try:
            names.add(psutil.Process(pid).name().lower())
        except Exception:
            pass

    # 2) 既知アプリ(display_names/categories)でトレイ常駐中のものを補完
    known = set(cfg.get("app_display_names", {}).keys()) | \
        set(cfg.get("categories", {}).keys())
    if known:
        try:
            for p in psutil.process_iter(["name"]):
                n = (p.info.get("name") or "").lower()
                if n in known:
                    names.add(n)
        except Exception:
            pass

    # ノイズプロセスを除外
    ignore = set(x.lower() for x in cfg.get("ignore_processes", []))
    return {n for n in names if n not in ignore}


class Monitor(threading.Thread):
    """計測スレッド。start() で常駐、stop() で停止。"""

    def __init__(self, db, cfg: dict):
        super().__init__(daemon=True, name="ActivityMonitor")
        self.db = db
        self.cfg = cfg
        self.classifier = Classifier(cfg)
        self._ignore = set(p.lower() for p in cfg.get("ignore_processes", []))
        self._stop = threading.Event()

        self._cur_key: tuple | None = None
        self._cur_cls: Classification | None = None
        self._cur_start: float = 0.0
        self._last_export_check = 0.0
        self.export_callback = None     # app.py が時刻ベースの自動エクスポートを差し込む

        # presence(起動中アプリ)蓄積
        self._presence: dict[tuple[str, str], list] = {}  # (day, process) -> [app, cat, sec]
        self._last_presence_ts = 0.0
        self._last_presence_flush = 0.0

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        interval = max(1, int(self.cfg.get("poll_interval_sec", 3)))
        idle_limit = float(self.cfg.get("idle_threshold_sec", 90))
        min_sec = float(self.cfg.get("min_session_sec", 2))
        presence_every = max(5, int(self.cfg.get("presence_sample_sec", 15)))
        # スリープ復帰時に長時間を一気に計上しないための delta 上限
        presence_cap = presence_every * 3
        self._last_presence_ts = time.time()
        self._last_presence_flush = time.time()

        while not self._stop.is_set():
            now = time.time()
            idle = get_idle_seconds()

            if idle >= idle_limit:
                # アイドル: 進行中の「アクティブ」セッションを閉じる
                self._flush(now, min_sec)
            else:
                process, title = get_active_window()
                if process and process in self._ignore:
                    process = ""        # ノイズプロセスは無視
                if process:
                    cls = self.classifier.classify(process, title)
                    key = (cls.process, cls.app, cls.category, cls.subcategory,
                           cls.full_path)
                    if key != self._cur_key:
                        self._flush(now, min_sec)
                        self._cur_key = key
                        self._cur_cls = cls
                        self._cur_start = now
                        if self.cfg.get("debug_log_titles"):
                            self._log_title(now, process, title, cls)

            # presence(起動中アプリ)サンプリング。アイドルでも「起動中」は計上する。
            if self.cfg.get("track_background", True) and \
                    now - self._last_presence_ts >= presence_every:
                delta = min(now - self._last_presence_ts, presence_cap)
                self._last_presence_ts = now
                self._sample_presence(now, delta)

            # presence フラッシュ(1 分毎)
            if now - self._last_presence_flush > 60:
                self._last_presence_flush = now
                self._flush_presence()

            # 自動エクスポート判定(1 分毎)
            if self.export_callback and now - self._last_export_check > 60:
                self._last_export_check = now
                try:
                    self.export_callback()
                except Exception:
                    pass

            self._stop.wait(interval)

        # 終了時に確定
        self._flush(time.time(), 0.0)
        self._flush_presence()

    def _sample_presence(self, now: float, delta: float) -> None:
        """起動中アプリ集合に delta 秒を加算(メモリ上)。"""
        if delta <= 0:
            return
        try:
            names = get_open_processes(self.cfg)
        except Exception:
            return
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        disp = self.cfg.get("app_display_names", {})
        cats = self.cfg.get("categories", {})
        for proc in names:
            app = disp.get(proc) or _fallback_name(proc)
            cat = cats.get(proc, "other")
            k = (day, proc)
            if k in self._presence:
                self._presence[k][2] += delta
            else:
                self._presence[k] = [app, cat, delta]

    def _flush_presence(self) -> None:
        """蓄積した presence を DB に upsert して初期化。"""
        if not self._presence:
            return
        snapshot = self._presence
        self._presence = {}
        try:
            by_day: dict[str, list] = {}
            for (day, proc), (app, cat, sec) in snapshot.items():
                by_day.setdefault(day, []).append((proc, app, cat, sec))
            for day, rows in by_day.items():
                self.db.add_presence_bulk(day, rows)
        except Exception:
            # 失敗時は取り込めた分を戻して次回再試行
            for k, v in snapshot.items():
                cur = self._presence.get(k)
                if cur:
                    cur[2] += v[2]
                else:
                    self._presence[k] = v

    def _log_title(self, ts: float, process: str, title: str, cls) -> None:
        """調整用: 生タイトルと分類結果をログファイルに追記する。"""
        try:
            from . import config
            import time as _t
            path = config.app_data_dir() / "titles_debug.log"
            line = (f"{_t.strftime('%Y-%m-%d %H:%M:%S', _t.localtime(ts))}\t"
                    f"{process}\t{cls.category}\t{cls.subcategory}\t{title}\n")
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def _flush(self, end_ts: float, min_sec: float) -> None:
        if self._cur_cls is None or self._cur_start <= 0:
            self._cur_key = None
            self._cur_cls = None
            return
        duration = end_ts - self._cur_start
        if duration >= min_sec:
            c = self._cur_cls
            self.db.add_session(
                start_ts=self._cur_start, end_ts=end_ts,
                process=c.process, app=c.app, category=c.category,
                subcategory=c.subcategory, full_path=c.full_path, title="")
        self._cur_key = None
        self._cur_cls = None
        self._cur_start = 0.0
