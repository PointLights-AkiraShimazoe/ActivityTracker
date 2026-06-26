"""SQLite データアクセス層.

1 行 = 1 セッション(同じアプリ+サブカテゴリに連続して滞在した区間)。
フォアグラウンドのアプリかサブカテゴリが変わる / アイドルになる度に
直前のセッションを確定して書き込む。
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, date, timedelta
from pathlib import Path

from . import config


_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    start_ts    REAL NOT NULL,        -- 開始 UNIX 時刻
    end_ts      REAL NOT NULL,        -- 終了 UNIX 時刻
    duration    REAL NOT NULL,        -- 秒
    day         TEXT NOT NULL,        -- 'YYYY-MM-DD' (開始時刻のローカル日付)
    process     TEXT NOT NULL,        -- 実行ファイル名(小文字)
    app         TEXT NOT NULL,        -- 表示アプリ名(メインカテゴリ)
    category    TEXT NOT NULL,        -- communication / creative / browser / other
    subcategory TEXT NOT NULL DEFAULT '',   -- 相手/チャンネル/ディレクトリ/サービス
    full_path   TEXT NOT NULL DEFAULT '',   -- creative の操作ファイルフルパス
    title       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);
CREATE INDEX IF NOT EXISTS idx_sessions_app ON sessions(app);

-- 起動中(バックグラウンド含む)アプリの日次累積。
-- アクティブ計測(sessions)とは別軸。1 アプリ/1 日で 1 行(秒を加算)。
CREATE TABLE IF NOT EXISTS presence (
    day      TEXT NOT NULL,
    process  TEXT NOT NULL,
    app      TEXT NOT NULL,
    category TEXT NOT NULL,
    seconds  REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (day, process)
);
CREATE INDEX IF NOT EXISTS idx_presence_day ON presence(day);
"""


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = str(path or config.DB_PATH)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    # -- 書き込み --------------------------------------------------------
    def add_session(self, *, start_ts: float, end_ts: float, process: str,
                    app: str, category: str, subcategory: str = "",
                    full_path: str = "", title: str = "") -> None:
        duration = max(0.0, end_ts - start_ts)
        day = datetime.fromtimestamp(start_ts).strftime("%Y-%m-%d")
        with self._lock:
            self._conn.execute(
                """INSERT INTO sessions
                   (start_ts, end_ts, duration, day, process, app,
                    category, subcategory, full_path, title)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (start_ts, end_ts, duration, day, process, app,
                 category, subcategory, full_path, title),
            )
            self._conn.commit()

    # -- 読み出し --------------------------------------------------------
    def sessions_for_day(self, day: str) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM sessions WHERE day = ? ORDER BY start_ts", (day,)
            )
            return cur.fetchall()

    def sessions_between(self, start_day: str, end_day: str) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM sessions WHERE day BETWEEN ? AND ? ORDER BY start_ts",
                (start_day, end_day),
            )
            return cur.fetchall()

    def app_totals(self, start_day: str, end_day: str) -> list[tuple[str, float]]:
        """期間内のアプリ別合計秒(降順)。"""
        with self._lock:
            cur = self._conn.execute(
                """SELECT app, SUM(duration) AS total FROM sessions
                   WHERE day BETWEEN ? AND ?
                   GROUP BY app ORDER BY total DESC""",
                (start_day, end_day),
            )
            return [(r["app"], r["total"]) for r in cur.fetchall()]

    def subcategory_totals(self, app: str, start_day: str,
                           end_day: str) -> list[tuple[str, float]]:
        """指定アプリのサブカテゴリ別合計秒(降順)。"""
        with self._lock:
            cur = self._conn.execute(
                """SELECT subcategory, SUM(duration) AS total FROM sessions
                   WHERE app = ? AND day BETWEEN ? AND ? AND subcategory <> ''
                   GROUP BY subcategory ORDER BY total DESC""",
                (app, start_day, end_day),
            )
            return [(r["subcategory"], r["total"]) for r in cur.fetchall()]

    def paths_for_app(self, app: str, start_day: str,
                      end_day: str) -> list[tuple[str, float]]:
        """creative アプリのフルパス別合計秒(ディレクトリ集約の入力)。"""
        with self._lock:
            cur = self._conn.execute(
                """SELECT full_path, SUM(duration) AS total FROM sessions
                   WHERE app = ? AND day BETWEEN ? AND ? AND full_path <> ''
                   GROUP BY full_path""",
                (app, start_day, end_day),
            )
            return [(r["full_path"], r["total"]) for r in cur.fetchall()]

    # -- presence(起動中) -----------------------------------------------
    def add_presence(self, day: str, process: str, app: str,
                     category: str, seconds: float) -> None:
        """起動時間を加算(日×プロセスでupsert)。"""
        if seconds <= 0:
            return
        with self._lock:
            self._conn.execute(
                """INSERT INTO presence (day, process, app, category, seconds)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(day, process)
                   DO UPDATE SET seconds = seconds + excluded.seconds""",
                (day, process, app, category, seconds),
            )
            self._conn.commit()

    def add_presence_bulk(self, day: str,
                          rows: list[tuple[str, str, str, float]]) -> None:
        """presence をまとめて加算。rows=(process, app, category, seconds)。"""
        rows = [r for r in rows if r[3] > 0]
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """INSERT INTO presence (day, process, app, category, seconds)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(day, process)
                   DO UPDATE SET seconds = seconds + excluded.seconds""",
                [(day, p, a, c, s) for (p, a, c, s) in rows],
            )
            self._conn.commit()

    def presence_totals(self, start_day: str,
                        end_day: str) -> list[tuple[str, str, float]]:
        """期間の起動時間 (app, category, 秒) を降順で返す。"""
        with self._lock:
            cur = self._conn.execute(
                """SELECT app, category, SUM(seconds) AS total FROM presence
                   WHERE day BETWEEN ? AND ?
                   GROUP BY app ORDER BY total DESC""",
                (start_day, end_day),
            )
            return [(r["app"], r["category"], r["total"]) for r in cur.fetchall()]

    def presence_for_day(self, day: str) -> list[tuple[str, str, float]]:
        return self.presence_totals(day, day)

    def day_presence_breakdown(self, day: str) -> dict:
        """共有エクスポート用: app -> {category, seconds}。"""
        out = {}
        for app, cat, sec in self.presence_for_day(day):
            out[app] = {"category": cat, "seconds": sec}
        return out

    def available_presence_days(self) -> list[str]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT DISTINCT day FROM presence ORDER BY day DESC")
            return [r["day"] for r in cur.fetchall()]

    def day_app_breakdown(self, day: str) -> dict:
        """1 日分を「アプリ -> {category, seconds, breakdown}」に集約。

        breakdown は creative ならフルパス->秒、それ以外はサブカテゴリ名->秒。
        共有エクスポート(チーム集計)用のコンパクト形式。
        """
        rows = self.sessions_for_day(day)
        apps: dict[str, dict] = {}
        for r in rows:
            app = r["app"]
            cat = r["category"]
            dur = r["duration"]
            a = apps.setdefault(app, {"category": cat, "seconds": 0.0, "breakdown": {}})
            a["seconds"] += dur
            if cat == "creative":
                key = r["full_path"] or r["subcategory"]
            else:
                key = r["subcategory"]
            if key:
                a["breakdown"][key] = a["breakdown"].get(key, 0.0) + dur
        return apps

    def available_days(self) -> list[str]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT DISTINCT day FROM sessions ORDER BY day DESC")
            return [r["day"] for r in cur.fetchall()]

    def total_seconds(self, start_day: str, end_day: str) -> float:
        with self._lock:
            cur = self._conn.execute(
                "SELECT SUM(duration) AS t FROM sessions WHERE day BETWEEN ? AND ?",
                (start_day, end_day),
            )
            r = cur.fetchone()
            return r["t"] or 0.0

    # -- メンテナンス ----------------------------------------------------
    def purge_old(self, retention_days: int) -> int:
        if retention_days <= 0:
            return 0
        cutoff = (date.today() - timedelta(days=retention_days)).strftime("%Y-%m-%d")
        with self._lock:
            cur = self._conn.execute("DELETE FROM sessions WHERE day < ?", (cutoff,))
            self._conn.execute("DELETE FROM presence WHERE day < ?", (cutoff,))
            self._conn.commit()
            return cur.rowcount

    def migrate_browser_apps(self, mapping: dict) -> int:
        """既存の browser セッションのうち、サブカテゴリが「アプリ統合対象」の
        サービス(Asana 等)のものを、そのアプリへ振り替える(冪等)。

        mapping: {サービス表示名: {"app": 名前, "category": カテゴリ}}
        戻り値: 振り替えた行数。
        """
        if not mapping:
            return 0
        total = 0
        with self._lock:
            for service, info in mapping.items():
                cur = self._conn.execute(
                    """UPDATE sessions
                       SET app = ?, category = ?, subcategory = ''
                       WHERE category = 'browser' AND subcategory = ?""",
                    (info["app"], info.get("category", "other"), service),
                )
                total += cur.rowcount
            if total:
                self._conn.commit()
        return total

    def close(self) -> None:
        with self._lock:
            self._conn.close()
