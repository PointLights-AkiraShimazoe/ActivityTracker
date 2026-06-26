"""チーム集計.

共有フォルダ内の全ユーザー JSON(sync.py が書き出したもの)を読み込み、
チーム全体のツール使用量・プロジェクト稼働率・個人ドリルダウンを計算する。
"""

from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass, field

from .classifier import aggregate_directories, DirNode


@dataclass
class UserData:
    user_id: str
    user_name: str
    generated_at_str: str
    days: dict          # day -> app -> {category, seconds, breakdown}  (アクティブ)
    presence_days: dict = field(default_factory=dict)  # day -> app -> {category, seconds}


def load_team(share_dir: str) -> list[UserData]:
    """共有フォルダ内の全ユーザーデータを読み込む。"""
    users: list[UserData] = []
    if not share_dir or not os.path.isdir(share_dir):
        return users
    for path in sorted(glob.glob(os.path.join(share_dir, "activity_share_*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            users.append(UserData(
                user_id=d.get("user_id", os.path.basename(path)),
                user_name=d.get("user_name") or d.get("user_id", "?"),
                generated_at_str=d.get("generated_at_str", ""),
                days=d.get("days", {}),
                presence_days=d.get("presence_days", {}),
            ))
        except Exception:
            continue
    return users


def _in_range(day: str, start_day: str, end_day: str) -> bool:
    return start_day <= day <= end_day


# ---------------------------------------------------------------------------
# 集計
# ---------------------------------------------------------------------------
def team_app_totals(users: list[UserData], start_day: str,
                    end_day: str) -> list[tuple[str, float]]:
    """チーム全体のアプリ別合計秒(降順)。"""
    totals: dict[str, float] = {}
    for u in users:
        for day, apps in u.days.items():
            if not _in_range(day, start_day, end_day):
                continue
            for app, info in apps.items():
                totals[app] = totals.get(app, 0.0) + info.get("seconds", 0.0)
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)


def app_usage_by_user(users: list[UserData], app: str, start_day: str,
                      end_day: str) -> list[tuple[str, float]]:
    """指定アプリを「誰がどれだけ使ったか」(user_name -> 秒, 降順)。"""
    per_user: dict[str, float] = {}
    for u in users:
        s = 0.0
        for day, apps in u.days.items():
            if not _in_range(day, start_day, end_day):
                continue
            if app in apps:
                s += apps[app].get("seconds", 0.0)
        if s > 0:
            per_user[u.user_name] = s
    return sorted(per_user.items(), key=lambda kv: kv[1], reverse=True)


def user_app_totals(user: UserData, start_day: str,
                    end_day: str) -> list[tuple[str, float]]:
    """個人のアプリ別合計秒(ドリルダウン用, 降順)。"""
    totals: dict[str, float] = {}
    for day, apps in user.days.items():
        if not _in_range(day, start_day, end_day):
            continue
        for app, info in apps.items():
            totals[app] = totals.get(app, 0.0) + info.get("seconds", 0.0)
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)


def collect_project_paths(users: list[UserData], start_day: str, end_day: str,
                          per_user: bool = False):
    """creative アプリの breakdown(フルパス)を集約入力として収集する。

    per_user=False: チーム全体の path->秒 を返す。
    per_user=True : user_name -> (path->秒) を返す。
    """
    if per_user:
        out: dict[str, dict[str, float]] = {}
        for u in users:
            acc: dict[str, float] = {}
            _accumulate_paths(u, start_day, end_day, acc)
            if acc:
                out[u.user_name] = acc
        return out
    acc: dict[str, float] = {}
    for u in users:
        _accumulate_paths(u, start_day, end_day, acc)
    return acc


def _accumulate_paths(user: UserData, start_day: str, end_day: str,
                      acc: dict[str, float]) -> None:
    for day, apps in user.days.items():
        if not _in_range(day, start_day, end_day):
            continue
        for app, info in apps.items():
            if info.get("category") != "creative":
                continue
            for path, sec in info.get("breakdown", {}).items():
                acc[path] = acc.get(path, 0.0) + sec


def project_utilization(users: list[UserData], start_day: str, end_day: str,
                        top_levels: int = 8) -> list[DirNode]:
    """チームのプロジェクト稼働(creative パスのディレクトリ集約, 上位分岐ノード)。"""
    paths = collect_project_paths(users, start_day, end_day)
    nodes = aggregate_directories(list(paths.items()))
    # 浅い分岐(depth<=1)= プロジェクトルート相当を抽出。
    # 複数ドライブをまたぐと depth0 に合成ルート "(ルート)" が出るので除外する。
    roots = [n for n in nodes if n.depth <= 1 and n.path not in ("(ルート)", "(不明)")]
    roots.sort(key=lambda n: n.seconds, reverse=True)
    return roots[:top_levels] if top_levels else roots


def project_utilization_by_user(users: list[UserData], project_path: str,
                                start_day: str, end_day: str) -> list[tuple[str, float]]:
    """指定プロジェクト(ディレクトリ前方一致)に各人が費やした秒(降順)。"""
    pp = project_path.replace("/", "\\").rstrip("\\").lower()
    per_user = collect_project_paths(users, start_day, end_day, per_user=True)
    out: dict[str, float] = {}
    for uname, paths in per_user.items():
        s = 0.0
        for path, sec in paths.items():
            if path.replace("/", "\\").lower().startswith(pp):
                s += sec
        if s > 0:
            out[uname] = s
    return sorted(out.items(), key=lambda kv: kv[1], reverse=True)


def team_presence_totals(users: list[UserData], start_day: str,
                         end_day: str) -> list[tuple[str, float]]:
    """チーム全体の起動時間(バックグラウンド含む)アプリ別合計秒(降順)。"""
    totals: dict[str, float] = {}
    for u in users:
        for day, apps in u.presence_days.items():
            if not _in_range(day, start_day, end_day):
                continue
            for app, info in apps.items():
                totals[app] = totals.get(app, 0.0) + info.get("seconds", 0.0)
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)


def presence_by_user(users: list[UserData], app: str, start_day: str,
                     end_day: str) -> list[tuple[str, float]]:
    """指定アプリの起動時間を「誰がどれだけ起動していたか」(降順)。"""
    per_user: dict[str, float] = {}
    for u in users:
        s = 0.0
        for day, apps in u.presence_days.items():
            if not _in_range(day, start_day, end_day):
                continue
            if app in apps:
                s += apps[app].get("seconds", 0.0)
        if s > 0:
            per_user[u.user_name] = s
    return sorted(per_user.items(), key=lambda kv: kv[1], reverse=True)


def user_presence_totals(user: UserData, start_day: str,
                         end_day: str) -> list[tuple[str, float]]:
    """個人の起動時間アプリ別合計秒(降順)。"""
    totals: dict[str, float] = {}
    for day, apps in user.presence_days.items():
        if not _in_range(day, start_day, end_day):
            continue
        for app, info in apps.items():
            totals[app] = totals.get(app, 0.0) + info.get("seconds", 0.0)
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)


def team_summary(users: list[UserData], start_day: str, end_day: str) -> dict:
    """ダッシュボード/レポート向けの要約一式。"""
    return {
        "user_count": len(users),
        "users": [(u.user_name, u.generated_at_str) for u in users],
        "app_totals": team_app_totals(users, start_day, end_day),
        "projects": project_utilization(users, start_day, end_day),
        "total_seconds": sum(s for _, s in team_app_totals(users, start_day, end_day)),
    }
