"""アプリ起動エントリ.

計測スレッド(Monitor)と トレイ UI(TrayApp)を起動し、
自動エクスポート/古いデータ削除のスケジューリングを行う。
二重起動はミューテックスで防止する。
"""

from __future__ import annotations

import sys
import time

from . import config
from .database import Database
from .monitor import Monitor
from .dashboard import TrayApp
from . import sync


def _single_instance() -> bool:
    """既に起動済みなら False。Windows ミューテックスで判定。"""
    try:
        import win32event
        import win32api
        import winerror
        h = win32event.CreateMutex(None, False, "Global\\ActivityTracker_Mutex")
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            return False
        _single_instance._handle = h   # GC されないよう保持
        return True
    except Exception:
        return True


def main() -> int:
    if not _single_instance():
        print("ActivityTracker は既に起動しています。")
        return 0

    cfg = config.load()
    db = Database()

    # 起動時に古いデータを掃除
    try:
        db.purge_old(int(cfg.get("retention_days", 400)))
    except Exception:
        pass

    # 既存データのうち、ブラウザ内サービスでアプリ統合対象(Asana 等)を振り替え
    try:
        db.migrate_browser_apps(cfg.get("browser_app_services", {}))
    except Exception:
        pass

    monitor = Monitor(db, cfg)

    # 自動エクスポートのスケジューリング(Monitor のループから 1 分毎に呼ばれる)
    state = {"last_export": 0.0}

    def export_check():
        if sync.should_export_now(cfg, state["last_export"]):
            path = sync.export_to_share(db, cfg)
            if path:
                state["last_export"] = time.time()

    monitor.export_callback = export_check
    monitor.start()

    tray = TrayApp(db, cfg, monitor)
    try:
        tray.run()
    finally:
        monitor.stop()
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
