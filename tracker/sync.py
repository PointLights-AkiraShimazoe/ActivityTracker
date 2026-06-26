"""共有フォルダへの個人データ自動エクスポート.

各個人クライアントが、自分の計測結果を共有フォルダ(NAS 等)へ
ユーザー単位の JSON ファイルとして書き出す。チーム集計(team.py)は
その共有フォルダ内の全ユーザーファイルを読み込んで集計する。

ファイル名: activity_share_<user_id>.json
内容: 直近 retention 期間の「日 -> アプリ -> {category, seconds, breakdown}」
"""

from __future__ import annotations

import getpass
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path


def default_user_id() -> str:
    return (os.environ.get("USERNAME") or getpass.getuser() or "user").strip()


def share_filename(user_id: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in user_id)
    return f"activity_share_{safe}.json"


def build_export(db, user_id: str, user_name: str, days_back: int = 120) -> dict:
    """共有用エクスポート辞書を構築する。"""
    today = date.today()
    start_day = (today - timedelta(days=max(1, days_back))).strftime("%Y-%m-%d")
    all_days = [d for d in db.available_days() if d >= start_day]
    days_payload = {}
    presence_payload = {}
    for d in all_days:
        days_payload[d] = db.day_app_breakdown(d)
    # presence は session が無い日にも存在し得る(前面化せず起動だけの日等)ので
    # presence 専用の日付一覧から独立して集める。
    try:
        pres_days = [d for d in db.available_presence_days() if d >= start_day]
        for d in pres_days:
            pb = db.day_presence_breakdown(d)
            if pb:
                presence_payload[d] = pb
    except Exception:
        presence_payload = {}
    return {
        "schema": 2,
        "user_id": user_id,
        "user_name": user_name,
        "generated_at": time.time(),
        "generated_at_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "days": days_payload,
        "presence_days": presence_payload,
    }


def export_to_share(db, cfg: dict) -> str | None:
    """設定に従って共有フォルダへ書き出す。書き出したパスを返す(無効なら None)。"""
    share = cfg.get("share", {})
    if not share.get("enabled"):
        return None
    folder = share.get("export_dir", "").strip()
    if not folder:
        return None
    try:
        p = Path(folder)
        p.mkdir(parents=True, exist_ok=True)
        user_id = share.get("user_id") or default_user_id()
        user_name = share.get("user_name") or user_id
        payload = build_export(db, user_id, user_name,
                               days_back=int(share.get("export_days_back", 120)))
        target = p / share_filename(user_id)
        tmp = p / (share_filename(user_id) + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, target)         # アトミック置換
        return str(target)
    except Exception:
        return None


def should_export_now(cfg: dict, last_export_epoch: float) -> bool:
    """自動エクスポートのタイミング判定。

    share.export_mode:
      "interval" -> export_interval_min 分毎
      "daily"    -> 毎日 export_time ("HH:MM") を過ぎて未送信なら送信
    """
    share = cfg.get("share", {})
    if not share.get("enabled"):
        return False
    mode = share.get("export_mode", "interval")
    now = time.time()
    if mode == "interval":
        interval = float(share.get("export_interval_min", 30)) * 60
        return (now - last_export_epoch) >= interval
    if mode == "daily":
        hhmm = share.get("export_time", "18:00")
        try:
            hh, mm = [int(x) for x in hhmm.split(":")]
        except Exception:
            hh, mm = 18, 0
        lt = time.localtime(now)
        target_today = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0,
                                    0, 0, -1))
        # 本日の指定時刻を過ぎ、かつ最後の送信が指定時刻より前なら送る
        return now >= target_today and last_export_epoch < target_today
    return False


# 共有設定のデフォルト(config.DEFAULTS にマージして使う)
SHARE_DEFAULTS = {
    "share": {
        "enabled": False,
        "export_dir": "",              # 例: \\\\NAS\\team\\activity_share
        "user_id": "",                 # 空なら Windows ユーザー名
        "user_name": "",               # 表示名(空なら user_id)
        "export_mode": "interval",     # "interval" | "daily"
        "export_interval_min": 30,
        "export_time": "18:00",
        "export_days_back": 120,
    }
}
