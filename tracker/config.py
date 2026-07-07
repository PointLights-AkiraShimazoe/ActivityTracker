"""設定の読み書き.

設定は %APPDATA%/ActivityTracker/config.json に保存する。
初回起動時はデフォルト設定を書き出す。各種カテゴリ判定の辞書もここで管理し、
ユーザーが JSON を直接編集して対応アプリを追加できるようにする。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "ActivityTracker"


def app_data_dir() -> Path:
    """設定・DB を置くユーザーフォルダ (%APPDATA%/ActivityTracker)."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_PATH = app_data_dir() / "config.json"
DB_PATH = app_data_dir() / "activity.db"

# ---------------------------------------------------------------------------
# デフォルト設定
# ---------------------------------------------------------------------------
# process: 実行ファイル名(小文字, .exe 込み)をキーにカテゴリを判定する。
#   - communication: サブカテゴリ = タイトルから推定したチャンネル/相手
#   - creative:      サブカテゴリ = 操作ファイルのディレクトリ(集約)
#   - browser:       サブカテゴリ = アクセス中サービス(タイトルから推定)
#   - other:         サブカテゴリ無し(アプリ自体がメイン)
#
# 重要: Slack / Asana / Chatwork などデスクトップアプリがある連絡ツールは
#       browser ではなく communication として「アプリ自体がメイン」になる。

DEFAULTS = {
    "poll_interval_sec": 3,          # アクティブウィンドウのポーリング間隔
    "idle_threshold_sec": 90,        # 無操作がこの秒数を超えたら計測を停止
    "min_session_sec": 2,            # これ未満の滞在は記録しない(瞬間的な切替を除外)
    "retention_days": 400,           # この日数より古いデータは自動削除(0で無制限)

    "track_background": True,        # 起動中(バックグラウンド含む)アプリも計測する
    "presence_sample_sec": 15,       # 起動中アプリのサンプリング間隔(秒)

    "theme": "system",               # "system"(OS追従) / "light" / "dark"

    # 計測から除外するプロセス(OS のシステム常駐・UWP ホスト等のノイズ)。
    "ignore_processes": [
        "applicationframehost.exe",   # UWP アプリのウィンドウホスト
        "textinputhost.exe",
        "searchhost.exe",
        "searchapp.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "systemsettings.exe",
        "lockapp.exe",
        "dwm.exe",
        "sihost.exe",
    ],

    # 表示名: process 名 -> 画面に出すアプリ名
    "app_display_names": {
        "maya.exe": "Maya",
        "photoshop.exe": "Photoshop",
        "illustrator.exe": "Illustrator",
        "afterfx.exe": "After Effects",
        "premiere.exe": "Premiere Pro",
        "blender.exe": "Blender",
        "3dsmax.exe": "3ds Max",
        "zbrush.exe": "ZBrush",
        "houdini.exe": "Houdini",
        "houdinifx.exe": "Houdini",
        "substance painter.exe": "Substance Painter",
        "designer.exe": "Substance Designer",
        "unrealeditor.exe": "Unreal Engine",
        "ue4editor.exe": "Unreal Engine",
        "ue5editor.exe": "Unreal Engine",
        "claude.exe": "Claude",
        "unity.exe": "Unity",
        "code.exe": "VS Code",
        "pycharm64.exe": "PyCharm",
        "slack.exe": "Slack",
        "chatwork.exe": "Chatwork",
        "ms-teams.exe": "Microsoft Teams",
        "teams.exe": "Microsoft Teams",
        "outlook.exe": "Outlook",
        "olk.exe": "Outlook (新)",
        "thunderbird.exe": "Thunderbird",
        "discord.exe": "Discord",
        "line.exe": "LINE",
        "zoom.exe": "Zoom",
        "mayapy.exe": "Maya (mayapy)",
        "windowsterminal.exe": "Windows Terminal",
        "wt.exe": "Windows Terminal",
        "p4v.exe": "P4V",
        "mspcmanager.exe": "PC Manager",
        "chrome.exe": "Google Chrome",
        "msedge.exe": "Microsoft Edge",
        "firefox.exe": "Firefox",
        "brave.exe": "Brave",
        "explorer.exe": "エクスプローラー",
        "winword.exe": "Word",
        "excel.exe": "Excel",
        "powerpnt.exe": "PowerPoint",
    },

    # カテゴリ分類: process 名 -> category
    "categories": {
        # 連絡ツール (デスクトップアプリ = アプリ自体がメイン、サブ = 相手/チャンネル)
        "slack.exe": "communication",
        "chatwork.exe": "communication",
        "ms-teams.exe": "communication",
        "teams.exe": "communication",
        "outlook.exe": "communication",
        "olk.exe": "communication",
        "thunderbird.exe": "communication",
        "discord.exe": "communication",
        "line.exe": "communication",
        "zoom.exe": "communication",
        # 制作ツール (サブ = 操作ファイルのディレクトリ集約)
        "mayapy.exe": "creative",
        "maya.exe": "creative",
        "photoshop.exe": "creative",
        "illustrator.exe": "creative",
        "afterfx.exe": "creative",
        "premiere.exe": "creative",
        "blender.exe": "creative",
        "3dsmax.exe": "creative",
        "zbrush.exe": "creative",
        "houdini.exe": "creative",
        "houdinifx.exe": "creative",
        "substance painter.exe": "creative",
        "designer.exe": "creative",
        # エクスプローラー: Maya 同様に「操作中フォルダの階層」を集約
        # (タイトルにフルパスを出す設定が必要。出ない場合はフォルダ名で表示)
        "explorer.exe": "creative",
        # ブラウザ (サブ = アクセス中サービス)
        "chrome.exe": "browser",
        "msedge.exe": "browser",
        "firefox.exe": "browser",
        "brave.exe": "browser",
    },

    # アプリ固有のサブカテゴリ抽出ルール(ウィンドウタイトルから)。
    # キー: process 名(小文字) または ブラウザ統合アプリの表示名。
    # mode:
    #   before_kw : 区切りで分割し、kw を含む要素の「直前」の要素を採用
    #               (例: "Map - MyProject - Unreal Editor" -> "MyProject")
    #   strip_kw  : タイトルから kw と区切りを除去した残り(例: Claude のセッション名)
    #   first     : 先頭要素(exclude に該当する語は飛ばす。P4V のワークスペース等)
    "app_subcategory": {
        "p4v.exe": {"mode": "first",
                    "exclude": ["p4v", "helix", "perforce", "visual client"]},
        "unrealeditor.exe": {"mode": "before_kw",
                             "kw": ["Unreal Editor", "Unreal Engine"]},
        "ue4editor.exe": {"mode": "before_kw",
                          "kw": ["Unreal Editor", "Unreal Engine"]},
        "ue5editor.exe": {"mode": "before_kw",
                          "kw": ["Unreal Editor", "Unreal Engine"]},
        "claude.exe": {"mode": "strip_kw", "kw": ["Claude"]},
        "Claude": {"mode": "strip_kw", "kw": ["Claude"]},   # ブラウザ統合の Claude
        "Asana": {"mode": "before_kw", "kw": ["Asana"]},    # 開いているプロジェクト
    },

    # ブラウザのタイトルから拾うサービス名のキーワード(部分一致, 小文字比較)。
    # title にこれらが含まれていれば、その表示名をサブカテゴリにする。
    "browser_services": {
        "youtube": "YouTube",
        "gmail": "Gmail",
        "google docs": "Google Docs",
        "google drive": "Google Drive",
        "spreadsheets": "Google Sheets",
        "github": "GitHub",
        "asana": "Asana",
        "notion": "Notion",
        "chatgpt": "ChatGPT",
        "claude": "Claude",
        "x.com": "X (Twitter)",
        "twitter": "X (Twitter)",
        "figma": "Figma",
        "miro": "Miro",
        "confluence": "Confluence",
        "jira": "Jira",
        "trello": "Trello",
        "qiita": "Qiita",
        "stack overflow": "Stack Overflow",
        "amazon": "Amazon",
        "slack": "Slack",
        "chatwork": "Chatwork",
        "discord": "Discord",
        "backlog": "Backlog",
    },

    # ブラウザで開いていても「アプリ自体」として計上・統合するサービス。
    # ここに該当する場合、ブラウザのサブカテゴリにせず app=指定アプリ へ振り替える
    # (例: ブラウザの Asana は Asana アプリの稼働として合算)。
    # キーは browser_services の表示名、値は振替先アプリ名とカテゴリ。
    "browser_app_services": {
        "Asana": {"app": "Asana", "category": "other"},
        "Notion": {"app": "Notion", "category": "other"},
        "ChatGPT": {"app": "ChatGPT", "category": "other"},
        "Claude": {"app": "Claude", "category": "other"},
        "Figma": {"app": "Figma", "category": "creative"},
        "Miro": {"app": "Miro", "category": "other"},
        "Confluence": {"app": "Confluence", "category": "other"},
        "Jira": {"app": "Jira", "category": "other"},
        "Trello": {"app": "Trello", "category": "other"},
        "Backlog": {"app": "Backlog", "category": "other"},
        "Slack": {"app": "Slack", "category": "communication"},
        "Chatwork": {"app": "Chatwork", "category": "communication"},
        "Discord": {"app": "Discord", "category": "communication"},
    },

    # 通話サービス判定。タイトルにキーワード(小文字・部分一致)を含むと「通話」とみなし、
    # サブカテゴリを「サービス名: 相手/会議名」として収集する(ブラウザ内の Meet/Zoom 等も対象)。
    # 専用デスクトップアプリ(zoom.exe 等)は process 名でも判定する。
    "call_services": {
        "process": {                   # 実行ファイル名 -> 通話サービス名
            "zoom.exe": "Zoom",
        },
        "title_keywords": {            # タイトルキーワード -> 通話サービス名
            "meet.google.com": "Google Meet",
            "google meet": "Google Meet",
            "zoom.us": "Zoom",
            "zoom meeting": "Zoom",
            "zoom ミーティング": "Zoom",
            "ハドル": "Slack ハドル",
            "huddle": "Slack ハドル",
            "通話中": "通話",
            "whereby": "Whereby",
            "gather": "Gather",
        },
    },

    # ブラウザの実行ファイル接尾辞(タイトル末尾から除去する用)
    "browser_title_suffixes": [
        " - Google Chrome", " - Microsoft​ Edge", " - Microsoft Edge",
        " - Mozilla Firefox", " - Brave",
    ],

    # 自動起動(ログオン時)の有効状態。実体はレジストリ側が真。表示用キャッシュ。
    "autostart": False,

    # 調整用: 有効にするとセッション切替時に生のウィンドウタイトルを
    # %APPDATA%/ActivityTracker/titles_debug.log に記録する。
    # 実環境で各アプリの実タイトルを集め、parse_* の調整材料にするための機能。
    "debug_log_titles": False,

    # チーム共有エクスポート設定。enabled=True で共有フォルダへ定期書き出し。
    "share": {
        "enabled": False,
        "export_dir": "",              # 例: \\\\NAS\\team\\activity_share
        "user_id": "",                 # 空なら Windows ユーザー名
        "user_name": "",               # 表示名(空なら user_id)
        "export_mode": "interval",     # "interval" | "daily"
        "export_interval_min": 30,
        "export_time": "18:00",
        "export_days_back": 120,
    },
}


def load() -> dict:
    """設定を読み込む。無ければデフォルトを書き出して返す。"""
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            # 新しいデフォルトキーを後方マージ(既存値は保持)
            merged = _deep_merge(DEFAULTS, data)
            return merged
        except (json.JSONDecodeError, OSError):
            pass
    save(DEFAULTS)
    return json.loads(json.dumps(DEFAULTS))


def save(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _deep_merge(base: dict, override: dict) -> dict:
    """base をベースに override を上書きしたコピーを返す(辞書は再帰マージ)。"""
    out = json.loads(json.dumps(base))
    for k, v in override.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out
