"""SF Symbols 的なベクター線画アイコン(Pillow で描画).

単色・丸端のストロークで描く軽量アイコン。テーマ色を渡して都度生成する。
ラスター画像生成や外部依存は使わず、全 DPI で鮮明・低負荷。

使い方:
    img = make_icon("chart", 24, "#0A84FF")          # PIL.Image (RGBA)
    photo = tk_icon("chart", 24, "#0A84FF")           # tk PhotoImage (要 root)
"""

from __future__ import annotations

SS = 4   # スーパーサンプリング倍率(アンチエイリアス用)


def _new(size: int):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _finish(img, size: int):
    from PIL import Image
    return img.resize((size, size), Image.LANCZOS)


def make_icon(name: str, size: int = 24, color: str = "#000000"):
    """名前のアイコンを PIL.Image(RGBA)で返す。"""
    img, d = _new(size)
    s = size * SS
    w = max(2, int(s * 0.07))           # ストローク幅
    col = color
    m = s * 0.2                          # 余白
    a, b = m, s - m                      # 描画域

    def line(x1, y1, x2, y2):
        d.line([(x1, y1), (x2, y2)], fill=col, width=w)
        r = w / 2
        for (x, y) in [(x1, y1), (x2, y2)]:
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)

    def rect(x1, y1, x2, y2, rad=None):
        rad = rad if rad is not None else s * 0.08
        d.rounded_rectangle([x1, y1, x2, y2], radius=rad, outline=col, width=w)

    def circle(cx, cy, r):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=w)

    cx = cy = s / 2

    if name == "chart":                  # 棒グラフ(ダッシュボード)
        base = b
        line(a, base, b, base)
        bw = (b - a) / 5
        heights = [0.45, 0.7, 0.3, 0.6]
        for i, h in enumerate(heights):
            x = a + bw * (i + 0.5)
            d.line([(x, base), (x, base - (base - a) * h)], fill=col, width=int(w * 1.6))

    elif name == "people":               # チーム(2人)
        circle(s * 0.38, s * 0.4, s * 0.13)
        d.arc([s * 0.2, s * 0.55, s * 0.56, s * 0.92], 180, 360, fill=col, width=w)
        circle(s * 0.66, s * 0.42, s * 0.1)
        d.arc([s * 0.54, s * 0.6, s * 0.84, s * 0.9], 250, 360, fill=col, width=w)

    elif name == "doc":                  # レポート(書類)
        rect(s * 0.28, s * 0.18, s * 0.72, s * 0.82, rad=s * 0.06)
        for fy in (0.38, 0.5, 0.62):
            line(s * 0.37, s * fy, s * 0.63, s * fy)

    elif name == "gear":                 # 設定(歯車)
        import math
        rr = s * 0.26
        for k in range(8):
            ang = math.radians(k * 45)
            x1 = cx + math.cos(ang) * rr
            y1 = cy + math.sin(ang) * rr
            x2 = cx + math.cos(ang) * (rr + s * 0.1)
            y2 = cy + math.sin(ang) * (rr + s * 0.1)
            d.line([(x1, y1), (x2, y2)], fill=col, width=int(w * 1.4))
        circle(cx, cy, rr)
        circle(cx, cy, s * 0.09)

    elif name == "sun":                  # ライト
        import math
        circle(cx, cy, s * 0.16)
        for k in range(8):
            ang = math.radians(k * 45)
            r1 = s * 0.26
            r2 = s * 0.36
            d.line([(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                    (cx + math.cos(ang) * r2, cy + math.sin(ang) * r2)],
                   fill=col, width=w)

    elif name == "moon":                 # ダーク
        from PIL import Image, ImageDraw
        mask, md = _new(size)
        md.ellipse([s * 0.3, s * 0.18, s * 0.78, s * 0.82], fill=col)
        md.ellipse([s * 0.46, s * 0.12, s * 0.95, s * 0.78], fill=(0, 0, 0, 0))
        img.alpha_composite(mask)

    elif name == "monitor":              # システム追従
        rect(s * 0.2, s * 0.24, s * 0.8, s * 0.64, rad=s * 0.05)
        line(s * 0.4, s * 0.78, s * 0.6, s * 0.78)
        line(cx, s * 0.64, cx, s * 0.78)

    elif name == "export":               # エクスポート(上矢印+トレイ)
        line(cx, s * 0.18, cx, s * 0.6)
        line(cx, s * 0.18, cx - s * 0.12, s * 0.32)
        line(cx, s * 0.18, cx + s * 0.12, s * 0.32)
        d.arc([a, s * 0.5, b, s * 0.92], 0, 180, fill=col, width=w)
        line(a + w / 2, s * 0.71, a + w / 2, s * 0.78)
        line(b - w / 2, s * 0.71, b - w / 2, s * 0.78)

    elif name == "clock":                # 時間
        circle(cx, cy, s * 0.3)
        line(cx, cy, cx, cy - s * 0.17)
        line(cx, cy, cx + s * 0.12, cy)

    elif name == "calendar":
        rect(s * 0.2, s * 0.24, s * 0.8, s * 0.8, rad=s * 0.05)
        line(s * 0.2, s * 0.38, s * 0.8, s * 0.38)
        line(s * 0.34, s * 0.18, s * 0.34, s * 0.3)
        line(s * 0.66, s * 0.18, s * 0.66, s * 0.3)

    elif name == "close":
        line(s * 0.32, s * 0.32, s * 0.68, s * 0.68)
        line(s * 0.68, s * 0.32, s * 0.32, s * 0.68)

    elif name == "logo":                 # アプリロゴ(時計+稼働の点)
        circle(cx, cy, s * 0.32)
        line(cx, cy, cx, cy - s * 0.18)
        line(cx, cy, cx + s * 0.14, cy + s * 0.04)
        d.ellipse([cx - w * 0.7, cy - w * 0.7, cx + w * 0.7, cy + w * 0.7], fill=col)

    else:                                # フォールバック: 丸
        circle(cx, cy, s * 0.28)

    return _finish(img, size)


def make_chip(name: str, size: int = 44, glyph_color: str = "#0A84FF",
              bg_color: str = "#E5F0FF", radius: int | None = None,
              glyph_frac: float = 0.54):
    """角丸カラーチップ(背景)＋中央グリフのアイコンを PIL.Image で返す。

    ポップで親しみやすい印象にするためのカラーチップ。
    """
    from PIL import Image, ImageDraw
    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rad = (radius * SS) if radius else s * 0.30
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=rad, fill=bg_color)
    chip = img.resize((size, size), Image.LANCZOS)
    g = max(8, int(size * glyph_frac))
    glyph = make_icon(name, g, glyph_color)
    off = (size - g) // 2
    chip.alpha_composite(glyph, (off, off))
    return chip


def tk_icon(name: str, size: int = 24, color: str = "#000000"):
    """tk で使える PhotoImage を返す(Tk root が必要)。"""
    from PIL import ImageTk
    return ImageTk.PhotoImage(make_icon(name, size, color))


def tk_chip(name: str, size: int = 44, glyph_color: str = "#0A84FF",
            bg_color: str = "#E5F0FF", radius: int | None = None):
    from PIL import ImageTk
    return ImageTk.PhotoImage(make_chip(name, size, glyph_color, bg_color, radius))
