"""PDF レポート出力(個人 / チーム).

matplotlib の PdfPages で複数ページの PDF を自前生成する(追加依存なし)。
日本語ラベルは util.setup_japanese_font() でフォント設定済み前提。
"""

from __future__ import annotations

import matplotlib
# GUI 非依存の Agg バックエンドに固定。アプリの Tk メインループ実行中に
# pyplot が GUI バックエンド(TkAgg)で図を作ろうとすると固まるため、それを防ぐ。
matplotlib.use("Agg")

from datetime import datetime

from .util import setup_japanese_font, fmt_hms, CATEGORY_COLORS, color_for_index
from .classifier import aggregate_directories


def _new_page(pdf, title, subtitle=""):
    from matplotlib.figure import Figure
    fig = Figure(figsize=(11.69, 8.27))        # A4 横(pyplot 非依存=スレッド安全)
    fig.suptitle(title, fontsize=18, x=0.07, ha="left", y=0.96)
    if subtitle:
        fig.text(0.07, 0.92, subtitle, fontsize=10, color="#5F6368")
    return fig


def _hbar(ax, labels, values, colors=None, unit="h"):
    import numpy as np
    y = list(range(len(labels)))[::-1]
    colors = colors or [color_for_index(i) for i in range(len(labels))]
    ax.barh(y, values, color=colors)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    for yi, v in zip(y, values):
        ax.text(v, yi, "  " + fmt_hms(v), va="center", fontsize=8)
    ax.set_xlabel("時間")
    ax.spines[["top", "right"]].set_visible(False)
    ax.margins(x=0.15)


# ---------------------------------------------------------------------------
# 個人レポート
# ---------------------------------------------------------------------------
def export_period_report(db, cfg, start_day: str, end_day: str,
                         out_path: str) -> str:
    setup_japanese_font()
    from matplotlib.backends.backend_pdf import PdfPages

    app_totals = db.app_totals(start_day, end_day)
    total = sum(v for _, v in app_totals)
    user_name = (cfg.get("share", {}).get("user_name")
                 or cfg.get("share", {}).get("user_id") or "個人")

    with PdfPages(out_path) as pdf:
        # --- 表紙 + アプリ別合計 ---
        fig = _new_page(pdf, "稼働レポート(個人)",
                        f"対象: {user_name}   期間: {start_day} 〜 {end_day}   "
                        f"総稼働: {fmt_hms(total)}   出力: "
                        f"{datetime.now():%Y-%m-%d %H:%M}")
        ax = fig.add_axes([0.07, 0.1, 0.5, 0.74])
        top = app_totals[:15]
        if top:
            _hbar(ax, [a for a, _ in top], [v for _, v in top],
                  colors=[CATEGORY_COLORS.get(_cat(db, a, start_day, end_day),
                                              "#9AA0A6") for a, _ in top])
        ax.set_title("アプリ別 稼働時間")
        # 円グラフ(カテゴリ比率)
        ax2 = fig.add_axes([0.62, 0.3, 0.32, 0.45])
        cat_tot = _category_totals(db, start_day, end_day)
        if cat_tot:
            ax2.pie([v for _, v in cat_tot],
                    labels=[f"{k}\n{fmt_hms(v)}" for k, v in cat_tot],
                    colors=[CATEGORY_COLORS.get(k, "#9AA0A6") for k, v in cat_tot],
                    autopct="%1.0f%%", textprops={"fontsize": 8})
            ax2.set_title("カテゴリ比率")
        pdf.savefig(fig)
        fig.clear()

        # --- 日別推移 ---
        fig = _new_page(pdf, "日別 稼働推移", f"{start_day} 〜 {end_day}")
        ax = fig.add_axes([0.08, 0.12, 0.86, 0.72])
        _daily_stacked(ax, db, start_day, end_day)
        pdf.savefig(fig)
        fig.clear()

        # --- 起動中アプリ(バックグラウンド含む) ---
        pres = db.presence_totals(start_day, end_day)
        if pres:
            active = dict(app_totals)
            fig = _new_page(pdf, "起動中アプリ(バックグラウンド含む)",
                            "アプリの起動時間(灰)とうちアクティブ時間(色)の比較")
            ax = fig.add_axes([0.28, 0.1, 0.66, 0.76])
            top = pres[:18]
            y = list(range(len(top)))[::-1]
            ax.barh(y, [s for _, _, s in top], color="#D0D4DA", label="起動")
            ax.barh(y, [active.get(a, 0.0) for a, _, _ in top],
                    color=[CATEGORY_COLORS.get(c, "#9AA0A6") for a, c, _ in top],
                    label="うちアクティブ")
            ax.set_yticks(y)
            ax.set_yticklabels([a for a, _, _ in top], fontsize=9)
            for yi, (a, _, s) in zip(y, top):
                ax.text(s, yi, "  " + fmt_hms(s), va="center", fontsize=7)
            ax.set_xlabel("時間")
            ax.legend(fontsize=8)
            ax.spines[["top", "right"]].set_visible(False)
            pdf.savefig(fig)
            fig.clear()

        # --- サブカテゴリ詳細(連絡 / ブラウザ) ---
        for app, _ in app_totals:
            cat = _cat(db, app, start_day, end_day)
            if cat in ("communication", "browser"):
                subs = db.subcategory_totals(app, start_day, end_day)[:12]
                if not subs:
                    continue
                fig = _new_page(pdf, f"{app} の内訳",
                                "連絡相手 / チャンネル別" if cat == "communication"
                                else "アクセスサービス別")
                ax = fig.add_axes([0.1, 0.12, 0.8, 0.72])
                _hbar(ax, [s for s, _ in subs], [v for _, v in subs])
                pdf.savefig(fig)
                fig.clear()

        # --- 制作ツール: ディレクトリ集約 ---
        for app, _ in app_totals:
            if _cat(db, app, start_day, end_day) != "creative":
                continue
            paths = db.paths_for_app(app, start_day, end_day)
            nodes = aggregate_directories(paths)
            if not nodes:
                continue
            fig = _new_page(pdf, f"{app} 作業ディレクトリ集約",
                            "同一フォルダ以下の作業量(分岐点単位)")
            _dir_table(fig, nodes[:25])
            pdf.savefig(fig)
            fig.clear()

    return out_path


def _cat(db, app, start_day, end_day):
    rows = db.sessions_between(start_day, end_day)
    for r in rows:
        if r["app"] == app:
            return r["category"]
    return "other"


def _category_totals(db, start_day, end_day):
    rows = db.sessions_between(start_day, end_day)
    tot = {}
    for r in rows:
        tot[r["category"]] = tot.get(r["category"], 0.0) + r["duration"]
    return sorted(tot.items(), key=lambda kv: kv[1], reverse=True)


def _daily_stacked(ax, db, start_day, end_day):
    from datetime import date, timedelta
    d0 = date.fromisoformat(start_day)
    d1 = date.fromisoformat(end_day)
    days = []
    dd = d0
    while dd <= d1:
        days.append(dd.isoformat())
        dd += timedelta(days=1)
    days = days[-31:]    # 直近 31 日に制限
    cats = ["creative", "communication", "browser", "other"]
    import numpy as np
    bottoms = np.zeros(len(days))
    for cat in cats:
        vals = []
        for day in days:
            rows = db.sessions_for_day(day)
            vals.append(sum(r["duration"] for r in rows if r["category"] == cat) / 3600)
        vals = np.array(vals)
        ax.bar(range(len(days)), vals, bottom=bottoms,
               color=CATEGORY_COLORS[cat], label=cat)
        bottoms += vals
    ax.set_xticks(range(len(days)))
    ax.set_xticklabels([d[5:] for d in days], rotation=90, fontsize=7)
    ax.set_ylabel("時間")
    ax.legend(fontsize=8, ncol=4)
    ax.spines[["top", "right"]].set_visible(False)


def _dir_table(fig, nodes):
    ax = fig.add_axes([0.07, 0.08, 0.86, 0.76])
    ax.axis("off")
    rows = []
    for n in nodes:
        indent = "    " * n.depth
        rows.append([indent + n.path, f"{n.file_count}", fmt_hms(n.seconds)])
    table = ax.table(cellText=rows,
                     colLabels=["ディレクトリ(インデント=階層)", "ファイル数", "稼働"],
                     colWidths=[0.74, 0.1, 0.16], loc="upper left", cellLoc="left")
    table.auto_set_font_size(False)
    table.set_fontsize(8)
    table.scale(1, 1.3)


# ---------------------------------------------------------------------------
# チームレポート
# ---------------------------------------------------------------------------
def export_team_report(users, start_day: str, end_day: str, out_path: str) -> str:
    setup_japanese_font()
    from matplotlib.backends.backend_pdf import PdfPages
    from . import team as team_mod

    with PdfPages(out_path) as pdf:
        app_totals = team_mod.team_app_totals(users, start_day, end_day)
        total = sum(v for _, v in app_totals)

        # --- 表紙: チーム全体ツール使用量 ---
        fig = _new_page(pdf, "チーム稼働レポート",
                        f"メンバー: {len(users)}名   期間: {start_day} 〜 {end_day}   "
                        f"総稼働: {fmt_hms(total)}   出力: {datetime.now():%Y-%m-%d %H:%M}")
        ax = fig.add_axes([0.07, 0.1, 0.55, 0.74])
        top = app_totals[:15]
        if top:
            _hbar(ax, [a for a, _ in top], [v for _, v in top])
        ax.set_title("チーム ツール使用量(アプリ別合計)")
        # メンバー一覧
        ax2 = fig.add_axes([0.66, 0.1, 0.3, 0.74])
        ax2.axis("off")
        lines = ["■ メンバー(最終エクスポート)"]
        for name, ts in [(u.user_name, u.generated_at_str) for u in users]:
            lines.append(f"・{name}  {ts}")
        ax2.text(0, 1, "\n".join(lines), va="top", fontsize=9)
        pdf.savefig(fig)
        fig.clear()

        # --- アプリ別: 誰がどれだけ(上位アプリごと) ---
        for app, _ in app_totals[:6]:
            by_user = team_mod.app_usage_by_user(users, app, start_day, end_day)
            if not by_user:
                continue
            fig = _new_page(pdf, f"{app}: メンバー別使用量", "誰がどのくらい使っているか")
            ax = fig.add_axes([0.12, 0.12, 0.76, 0.72])
            _hbar(ax, [u for u, _ in by_user], [v for _, v in by_user])
            pdf.savefig(fig)
            fig.clear()

        # --- チーム 起動量(バックグラウンド含む) ---
        pres = team_mod.team_presence_totals(users, start_day, end_day)
        if pres:
            active = dict(app_totals)
            fig = _new_page(pdf, "チーム 起動量(バックグラウンド含む)",
                            "アプリ起動時間(灰)とうちアクティブ時間(青)の比較")
            ax = fig.add_axes([0.22, 0.1, 0.72, 0.76])
            top = pres[:18]
            y = list(range(len(top)))[::-1]
            ax.barh(y, [s for _, s in top], color="#D0D4DA", label="起動")
            ax.barh(y, [active.get(a, 0.0) for a, _ in top],
                    color="#4C8BF5", label="うちアクティブ")
            ax.set_yticks(y)
            ax.set_yticklabels([a for a, _ in top], fontsize=9)
            for yi, (a, s) in zip(y, top):
                ax.text(s, yi, "  " + fmt_hms(s), va="center", fontsize=7)
            ax.set_xlabel("時間")
            ax.legend(fontsize=8)
            ax.spines[["top", "right"]].set_visible(False)
            pdf.savefig(fig)
            fig.clear()

        # --- プロジェクト稼働率 ---
        projects = team_mod.project_utilization(users, start_day, end_day)
        if projects:
            fig = _new_page(pdf, "プロジェクト稼働率",
                            "制作ツールの作業ディレクトリ(プロジェクトルート)別")
            ax = fig.add_axes([0.07, 0.12, 0.5, 0.72])
            ptot = sum(n.seconds for n in projects)
            ax.pie([n.seconds for n in projects],
                   labels=[f"{_short(n.path)}\n{fmt_hms(n.seconds)}" for n in projects],
                   autopct="%1.0f%%", textprops={"fontsize": 8})
            ax.set_title("プロジェクト別 稼働比率")
            # 各プロジェクトのメンバー内訳
            ax2 = fig.add_axes([0.6, 0.12, 0.36, 0.72])
            ax2.axis("off")
            lines = []
            for n in projects[:6]:
                lines.append(f"■ {_short(n.path)}  ({fmt_hms(n.seconds)})")
                for uname, sec in team_mod.project_utilization_by_user(
                        users, n.path, start_day, end_day)[:6]:
                    lines.append(f"   ・{uname}: {fmt_hms(sec)}")
                lines.append("")
            ax2.text(0, 1, "\n".join(lines), va="top", fontsize=8.5)
            pdf.savefig(fig)
            fig.clear()

    return out_path


def _short(path: str, keep: int = 3) -> str:
    parts = path.replace("/", "\\").split("\\")
    parts = [p for p in parts if p]
    if len(parts) <= keep:
        return path
    return "…\\" + "\\".join(parts[-keep:])
