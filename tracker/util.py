"""共通ユーティリティ(日本語フォント設定・時間整形・色)."""

from __future__ import annotations

_FONT_READY = False


def log_error(context: str = "") -> None:
    """未処理例外のトレースバックを %APPDATA%/ActivityTracker/errors.log に追記。"""
    import traceback
    import time
    try:
        from . import config
        path = config.app_data_dir() / "errors.log"
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')}  {context} ===\n")
            f.write(traceback.format_exc())
    except Exception:
        pass


def setup_japanese_font() -> None:
    """matplotlib の既定フォントを日本語対応にする(Windows 標準フォント優先)。"""
    global _FONT_READY
    if _FONT_READY:
        return
    try:
        import matplotlib
        from matplotlib import font_manager
        candidates = ["Yu Gothic", "Meiryo", "MS Gothic", "Noto Sans CJK JP",
                      "BIZ UDGothic", "Hiragino Sans"]
        available = {f.name for f in font_manager.fontManager.ttflist}
        chosen = next((c for c in candidates if c in available), None)
        if chosen:
            matplotlib.rcParams["font.family"] = chosen
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass
    _FONT_READY = True


def fmt_hms(seconds: float) -> str:
    """秒 -> '2h30m' 形式。"""
    seconds = int(seconds)
    h = seconds // 3600
    m = (seconds % 3600) // 60
    if h and m:
        return f"{h}h{m:02d}m"
    if h:
        return f"{h}h"
    if m:
        return f"{m}m"
    return f"{seconds}s"


def fmt_hours(seconds: float) -> str:
    return f"{seconds / 3600:.1f}h"


# カテゴリ別の基準色
CATEGORY_COLORS = {
    "creative": "#4C8BF5",
    "communication": "#34A853",
    "browser": "#FBBC05",
    "other": "#9AA0A6",
}


def color_for_index(i: int) -> str:
    palette = ["#4C8BF5", "#34A853", "#FBBC05", "#EA4335", "#A142F4",
               "#24C1E0", "#FF6D01", "#9AA0A6", "#5F6368", "#1A73E8"]
    return palette[i % len(palette)]
