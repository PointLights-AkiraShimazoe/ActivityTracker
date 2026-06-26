"""テーマ(system / light / dark)と配色パレット.

デザイン方針: Apple 的なミニマル・余白重視・単一アクセント・低彩度の中間色。
Microsoft PC Manager のようなカード基調のフラットデザインに、Apple の
クリアさ(Clarity / Deference / Depth)を重ねる。

- "system": OS のライト/ダーク設定に追従(既定)
- "light" / "dark": 明示指定
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 配色パレット(Apple System Colors 準拠の落ち着いたトーン)
# ---------------------------------------------------------------------------
LIGHT = {
    "name": "light",
    "window": "#F2F2F7",      # ウィンドウ地(Apple systemGroupedBackground)
    "surface": "#FFFFFF",     # カード面
    "surface_alt": "#F5F5F7",  # 副次サーフェス
    "elevated": "#FFFFFF",
    "hover": "#ECECF1",        # ホバー面
    "pressed": "#E1E1E8",
    "border": "#E3E3E8",       # 罫線
    "separator": "#E8E8ED",
    "text": "#1D1D1F",         # 主要テキスト(Apple near-black)
    "text_secondary": "#6E6E73",
    "text_tertiary": "#9A9AA0",
    "accent": "#0A84FF",       # アクセント(Apple blue)
    "accent_text": "#FFFFFF",
    "accent_soft": "#E8F1FF",  # アクセント淡色面
    "shadow": "#00000022",
    # カテゴリ色
    "cat_creative": "#0A84FF",
    "cat_communication": "#34C759",
    "cat_browser": "#FF9F0A",
    "cat_other": "#8E8E93",
    "track": "#E3E3E8",        # バー背景(起動時間の灰)
    # カラフルなチップ(ポップ感)。glyph 色 / 背景淡色 のペア。
    "chip_blue": "#0A84FF", "chip_blue_bg": "#E4F0FF",
    "chip_green": "#1FB85C", "chip_green_bg": "#E2F7EA",
    "chip_amber": "#FF9500", "chip_amber_bg": "#FFF0DA",
    "chip_purple": "#AF52DE", "chip_purple_bg": "#F5E9FC",
    "chip_pink": "#FF375F", "chip_pink_bg": "#FFE6EC",
}

DARK = {
    "name": "dark",
    "window": "#1C1C1E",       # Apple systemBackground (dark)
    "surface": "#2C2C2E",      # カード面
    "surface_alt": "#242426",
    "elevated": "#3A3A3C",
    "hover": "#3A3A3C",
    "pressed": "#48484A",
    "border": "#3A3A3C",
    "separator": "#38383A",
    "text": "#F5F5F7",
    "text_secondary": "#AEAEB2",
    "text_tertiary": "#8E8E93",
    "accent": "#0A84FF",
    "accent_text": "#FFFFFF",
    "accent_soft": "#0E2A47",
    "shadow": "#00000066",
    "cat_creative": "#0A84FF",
    "cat_communication": "#30D158",
    "cat_browser": "#FF9F0A",
    "cat_other": "#98989D",
    "track": "#48484A",
    "chip_blue": "#0A84FF", "chip_blue_bg": "#103154",
    "chip_green": "#30D158", "chip_green_bg": "#143A22",
    "chip_amber": "#FF9F0A", "chip_amber_bg": "#3E2D0E",
    "chip_purple": "#BF5AF2", "chip_purple_bg": "#321C40",
    "chip_pink": "#FF6482", "chip_pink_bg": "#3F1622",
}

PALETTES = {"light": LIGHT, "dark": DARK}

# 透明ウィンドウのキー色(パレットに出現しない色)
TRANSPARENT_KEY = "#FF00FF"


def detect_system() -> str:
    """OS のライト/ダーク設定を返す('light' / 'dark')。失敗時は 'light'。"""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return "light" if val else "dark"
    except Exception:
        return "light"


def resolve(mode: str) -> str:
    """設定値(system/light/dark)を実際の light/dark に解決する。"""
    if mode == "dark":
        return "dark"
    if mode == "light":
        return "light"
    return detect_system()


class Theme:
    """現在のテーマ状態を保持し、配色取得と ttk スタイル適用を行う。"""

    def __init__(self, mode: str = "system"):
        self.mode = mode
        self.name = resolve(mode)
        self.pal = PALETTES[self.name]

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.name = resolve(mode)
        self.pal = PALETTES[self.name]

    def c(self, key: str) -> str:
        return self.pal.get(key, "#000000")

    def category_color(self, category: str) -> str:
        return self.pal.get(f"cat_{category}", self.pal["cat_other"])

    # -- ttk スタイル ----------------------------------------------------
    def apply_ttk(self, root) -> None:
        """ttk ウィジェット全体にテーマ配色を適用する。"""
        from tkinter import ttk
        p = self.pal
        style = ttk.Style(root)
        try:
            style.theme_use("clam")        # 配色を細かく制御できる土台
        except Exception:
            pass
        fam = "Yu Gothic UI"
        style.configure(".", background=p["window"], foreground=p["text"],
                        fieldbackground=p["surface"], bordercolor=p["border"],
                        focuscolor=p["accent"], font=(fam, 12))
        style.configure("TFrame", background=p["window"])
        style.configure("Card.TFrame", background=p["surface"])
        style.configure("TLabel", background=p["window"], foreground=p["text"],
                        font=(fam, 12))
        style.configure("Card.TLabel", background=p["surface"], foreground=p["text"])
        style.configure("Muted.TLabel", background=p["window"],
                        foreground=p["text_secondary"])
        style.configure("CardMuted.TLabel", background=p["surface"],
                        foreground=p["text_secondary"])
        style.configure("Title.TLabel", background=p["window"], foreground=p["text"],
                        font=(fam, 19, "bold"))
        style.configure("H2.TLabel", background=p["surface"], foreground=p["text"],
                        font=(fam, 14, "bold"))

        # ボタン(フラット・丸み・ゆったり)
        style.configure("TButton", background=p["surface"], foreground=p["text"],
                        bordercolor=p["border"], focusthickness=0, relief="flat",
                        padding=(16, 10), font=(fam, 12))
        style.map("TButton",
                  background=[("active", p["hover"]), ("pressed", p["pressed"])],
                  bordercolor=[("active", p["accent"])])
        style.configure("Accent.TButton", background=p["accent"],
                        foreground=p["accent_text"], relief="flat", padding=(18, 11),
                        font=(fam, 12, "bold"))
        style.map("Accent.TButton",
                  background=[("active", p["accent"]), ("pressed", p["accent"])])

        # Treeview(行間ゆったり・文字大きめ)
        style.configure("Treeview", background=p["surface"],
                        fieldbackground=p["surface"], foreground=p["text"],
                        bordercolor=p["border"], rowheight=32, relief="flat",
                        font=(fam, 12))
        style.configure("Treeview.Heading", background=p["surface_alt"],
                        foreground=p["text_secondary"], relief="flat",
                        font=(fam, 11))
        style.map("Treeview",
                  background=[("selected", p["accent_soft"])],
                  foreground=[("selected", p["text"])])
        style.map("Treeview.Heading", background=[("active", p["hover"])])

        # Notebook(タブ)
        style.configure("TNotebook", background=p["window"], borderwidth=0)
        style.configure("TNotebook.Tab", background=p["window"],
                        foreground=p["text_secondary"], padding=(18, 10),
                        borderwidth=0, font=(fam, 12))
        style.map("TNotebook.Tab",
                  background=[("selected", p["surface"])],
                  foreground=[("selected", p["accent"])])

        style.configure("TCheckbutton", background=p["surface"], foreground=p["text"],
                        font=(fam, 12))
        style.map("TCheckbutton", background=[("active", p["surface"])])
        style.configure("TRadiobutton", background=p["surface"], foreground=p["text"],
                        font=(fam, 12))
        style.map("TRadiobutton", background=[("active", p["surface"])])
        style.configure("TEntry", fieldbackground=p["surface"], foreground=p["text"],
                        bordercolor=p["border"], insertcolor=p["text"], padding=4)
        style.configure("TSeparator", background=p["separator"])

    # -- matplotlib ------------------------------------------------------
    def apply_matplotlib(self) -> None:
        """matplotlib の地色・文字色をテーマに合わせる。"""
        try:
            import matplotlib as mpl
            p = self.pal
            mpl.rcParams.update({
                "figure.facecolor": p["surface"],
                "axes.facecolor": p["surface"],
                "savefig.facecolor": p["surface"],
                "text.color": p["text"],
                "axes.labelcolor": p["text_secondary"],
                "xtick.color": p["text_secondary"],
                "ytick.color": p["text_secondary"],
                "axes.edgecolor": p["border"],
                "grid.color": p["separator"],
                # 大きめフォントで親しみやすく
                "font.size": 12,
                "axes.titlesize": 16,
                "axes.titleweight": "bold",
                "xtick.labelsize": 11,
                "ytick.labelsize": 11,
            })
        except Exception:
            pass
