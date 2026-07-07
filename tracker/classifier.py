"""ウィンドウタイトル解析によるカテゴリ / サブカテゴリ判定とディレクトリ集約.

このモジュールは OS 非依存(純粋な文字列処理)なので単体テストしやすい。
monitor.py から (process_name, title) を受け取り、保存用の分類結果を返す。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Windows のフルパスらしき部分を拾う正規表現
#   例: C:\GameStudio\Projects\... / C:/Game/... / \\nas\share\...
_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]|\\\\)[^\t\r\n*\"<>|?]+", re.UNICODE
)


@dataclass
class Classification:
    process: str          # 実行ファイル名(小文字)
    app: str              # 表示アプリ名
    category: str         # communication / creative / browser / other
    subcategory: str      # 相手/チャンネル/ディレクトリ/サービス("" 可)
    full_path: str        # creative のフルパス("" 可)


class Classifier:
    def __init__(self, cfg: dict):
        self.cfg = cfg

    # -- 公開 API --------------------------------------------------------
    def classify(self, process: str, title: str) -> Classification:
        process = (process or "").lower()
        title = title or ""
        app = self.cfg["app_display_names"].get(process, _fallback_app_name(process))
        category = self.cfg["categories"].get(process, "other")

        # 通話サービス(Zoom / Google Meet / Slack ハドル等)を最優先で判定。
        # 全ての通話は category="communication" 扱いで、サブ = 「サービス: 相手/会議名」。
        call = detect_call(process, title, self.cfg)
        if call:
            return Classification(process, app, "communication", call, "")

        if category == "creative":
            full_path = extract_path(title)
            if full_path:
                # 集約前は「ファイルの親ディレクトリ」を暫定で入れる。
                # 期間集約は aggregate_directories() が full_path 群から行う。
                sub = parent_dir(full_path)
            else:
                # フルパスが取れない場合(エクスプローラー等)はフォルダ/窓名で代替
                sub = _title_remainder(title, app)
            return Classification(process, app, category, sub, full_path)

        if category == "communication":
            sub = parse_communication(process, title)
            return Classification(process, app, category, sub, "")

        if category == "browser":
            sub = parse_browser_service(title, self.cfg)
            # デスクトップアプリとしても存在するサービス(Asana 等)は、
            # ブラウザのサブカテゴリにせず、そのアプリ自体として計上・統合する。
            promo = self.cfg.get("browser_app_services", {}).get(sub)
            if promo:
                # ブラウザ接尾辞を除いたタイトルからアプリ固有サブカテゴリを抽出
                clean = _strip_browser_suffix(title, self.cfg)
                sub2 = extract_app_subcategory(promo["app"], promo["app"],
                                               clean, self.cfg)
                return Classification(process, promo["app"],
                                      promo.get("category", "other"), sub2, "")
            return Classification(process, app, category, sub, "")

        # その他: アプリ固有のサブカテゴリ抽出ルールがあれば適用
        sub = extract_app_subcategory(process, app, title, self.cfg)
        return Classification(process, app, "other", sub, "")


# ---------------------------------------------------------------------------
# タイトル解析ヘルパ
# ---------------------------------------------------------------------------
def _fallback_app_name(process: str) -> str:
    """辞書に無いアプリ名を実行ファイル名から整形(例: 'foobar.exe' -> 'Foobar')。"""
    if not process:
        return "(不明)"
    name = re.sub(r"\.exe$", "", process)
    return name[:1].upper() + name[1:]


def extract_path(title: str) -> str:
    """タイトル中の最初のフルパスらしき文字列を返す(無ければ '')。"""
    m = _PATH_RE.search(title)
    if not m:
        return ""
    path = m.group(0).strip()
    # 末尾の装飾(' *', ' @ 100%', ']' 等)を削る
    path = re.sub(r"[\s*@].*$", "", path)
    path = path.rstrip(" \t]),;")
    return path


def normalize_path(path: str) -> str:
    """区切りを '\\' に統一し末尾区切りを除去。"""
    p = path.replace("/", "\\").rstrip("\\")
    return p


def split_components(path: str) -> list[str]:
    """正規化パスをドライブ/UNC を保持して components に分解。"""
    p = normalize_path(path)
    if not p:
        return []
    if p.startswith("\\\\"):
        # UNC: \\server\share\...
        rest = p[2:]
        parts = [seg for seg in rest.split("\\") if seg]
        if not parts:
            return []
        return ["\\\\" + parts[0]] + parts[1:]
    parts = [seg for seg in p.split("\\") if seg]
    return parts


def parent_dir(path: str) -> str:
    comps = split_components(path)
    if len(comps) <= 1:
        return normalize_path(path)
    return _join(comps[:-1])


def _join(comps: list[str]) -> str:
    if not comps:
        return ""
    if comps[0].startswith("\\\\"):
        return comps[0] + "\\" + "\\".join(comps[1:]) if len(comps) > 1 else comps[0]
    if re.match(r"^[A-Za-z]:$", comps[0]):
        return comps[0] + "\\" + "\\".join(comps[1:]) if len(comps) > 1 else comps[0] + "\\"
    return "\\".join(comps)


def parse_communication(process: str, title: str) -> str:
    """連絡ツールのタイトルから「相手 / チャンネル」を推定する。

    各アプリのタイトル例:
      Slack:    "general (チャンネル) - PointLights - Slack"
                "山田太郎 (ダイレクトメッセージ) - PointLights - Slack"
      Chatwork: "山田太郎 - Chatwork"  /  "プロジェクトX - Chatwork"
      Teams:    "チャンネル名 | チーム名 | Microsoft Teams"
      Discord:  "#general | サーバー名 - Discord"
    共通方針: 区切り(' - ' / ' | ')で分割し、アプリ名やワークスペース等の
    末尾要素を捨て、先頭の意味要素を相手/チャンネルとして採用する。
    """
    t = title.strip()
    if not t:
        return ""

    # アプリ名そのものの末尾を除去
    t = re.sub(r"\s*[-|]\s*(Slack|Chatwork|Microsoft Teams|Teams|Discord|Outlook)\s*$",
               "", t, flags=re.IGNORECASE)
    if not t:
        return ""

    # 区切りで分割(' - ' か ' | ')
    parts = re.split(r"\s+[-|]\s+", t)
    parts = [p.strip() for p in parts if p.strip()]
    if not parts:
        return ""

    head = parts[0]
    # 相手名/チャンネル名として見やすいよう括弧注記は除去する
    head = re.sub(r"\s*[（(].*?[)）]\s*$", "", head).strip()
    # 通知件数プレフィックス "(3) " を除去
    head = re.sub(r"^\(\d+\)\s*", "", head).strip()
    return head or parts[0]


def detect_call(process: str, title: str, cfg: dict) -> str | None:
    """通話サービスを判定し、サブカテゴリ「サービス: 相手/会議名」を返す。

    通話でなければ None。Zoom デスクトップ等は process 名でも判定する。
    相手/会議名はタイトルから可能な範囲で抽出(取れなければサービス名のみ)。
    """
    call_cfg = cfg.get("call_services", {})
    low = (title or "").lower()

    # 1) 実行ファイル名で判定(Zoom 等の専用アプリ)
    service = call_cfg.get("process", {}).get(process)

    # 2) タイトルキーワードで判定
    if not service:
        for kw, name in call_cfg.get("title_keywords", {}).items():
            if kw.lower() in low:
                service = name
                break
    if not service:
        return None

    # 汎用キーワード("通話"等)で拾った場合はアプリ表示名をサービス名に使う
    # (例: Teams の通話 -> "Microsoft Teams: 相手")。専用サービス名は維持する。
    if service == "通話":
        service = cfg.get("app_display_names", {}).get(process, service)

    name = _extract_call_name(title, cfg)
    return f"{service}: {name}" if name else service


# 通話タイトルから除去する語(長いものから順に。日本語の通話文脈句を含む)
_CALL_NOISE = [
    "Microsoft Teams", "Google Meet", "Zoom Meeting", "Zoom ミーティング",
    "meet.google.com", "zoom.us",
    "との通話中", "との通話", "でハドル中", "でハドル", "にて通話", "通話中",
    "ハドル中", "会議中", "Whereby", "Gather", "Huddle", "ハドル",
    "Zoom", "Teams", "Slack", "Meet", "通話",
]


def _extract_call_name(title: str, cfg: dict) -> str:
    """通話タイトルから相手/会議名を抽出する(best effort)。"""
    t = title or ""
    for suf in cfg.get("browser_title_suffixes", []):
        if t.endswith(suf):
            t = t[: -len(suf)]
            break

    parts = [p.strip() for p in re.split(r"\s+[-|]\s+", t) if p.strip()]
    for p in parts:
        # URL / ドメイン / 会議ID らしき要素はスキップ
        if "/" in p or "://" in p or re.search(
                r"[\w.-]+\.(com|us|net|org|io|google|jp)", p, re.IGNORECASE):
            continue
        pl = p
        for n in _CALL_NOISE:
            pl = re.sub(re.escape(n), "", pl, flags=re.IGNORECASE)
        pl = re.sub(r"^\(\d+\)\s*", "", pl)
        # 前後の助詞・記号・空白を除去
        pl = pl.strip(" 　-|:：()（）")
        pl = re.sub(r"^(と|で|の|にて)\s*", "", pl)
        pl = re.sub(r"\s*(と|で|の|にて)$", "", pl).strip()
        # 英数字とハイフンのみ(会議ID)は不採用
        if pl and not re.fullmatch(r"[a-z0-9\-]{4,}", pl, re.IGNORECASE):
            return pl
    return ""


def _strip_browser_suffix(title: str, cfg: dict) -> str:
    t = title or ""
    for suf in cfg.get("browser_title_suffixes", []):
        if t.endswith(suf):
            return t[: -len(suf)]
    # 既知接尾辞が無い場合も末尾のブラウザ名を緩く除去
    t = re.sub(r"\s*[-–—]\s*(Google Chrome|Microsoft Edge|Mozilla Firefox|Brave)\s*$",
               "", t)
    return t


def _split_segments(title: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s+[-–—|:：]\s+", title or "") if p.strip()]


def _title_remainder(title: str, app: str) -> str:
    """タイトルからアプリ名/区切りを除いた残り(フォルダ名・窓名の代替)。"""
    t = (title or "").strip()
    if not t:
        return ""
    if app:
        t = re.sub(re.escape(app), "", t, flags=re.IGNORECASE)
    parts = _split_segments(t)
    return parts[0] if parts else t.strip(" -–—|:：")


def extract_app_subcategory(key_process: str, app: str, title: str,
                            cfg: dict) -> str:
    """アプリ固有のサブカテゴリ抽出ルール(config.app_subcategory)を適用する。"""
    rules = cfg.get("app_subcategory", {})
    rule = rules.get(key_process) or rules.get(app)
    if not rule:
        return ""
    return _apply_subcat_rule(rule, title)


def _apply_subcat_rule(rule: dict, title: str) -> str:
    t = (title or "").strip()
    if not t:
        return ""
    mode = rule.get("mode")
    kws = rule.get("kw", [])
    parts = _split_segments(t)

    if mode == "before_kw":
        for i, p in enumerate(parts):
            if any(k.lower() in p.lower() for k in kws):
                return parts[i - 1] if i - 1 >= 0 else ""
        return parts[0] if parts else ""

    if mode == "strip_kw":
        out = t
        for k in kws:
            out = re.sub(re.escape(k), "", out, flags=re.IGNORECASE)
        out = re.sub(r"\s+[-–—|:：]\s+", " ", out).strip(" -–—|:：　")
        return out

    if mode == "first":
        excl = [e.lower() for e in rule.get("exclude", [])]
        for p in parts:
            pl = p.lower()
            if not any(x in pl for x in excl):
                return p
        return ""

    return ""


def parse_browser_service(title: str, cfg: dict) -> str:
    """ブラウザのタイトルからアクセス中サービスを推定する。

    既知サービスのキーワード一致を優先。無ければタイトル末尾セグメント
    (アプリ接尾辞除去後の最後の ' - ' 区切り)をサービス名として使う。
    """
    if not title.strip():
        return "(その他)"
    low = title.lower()
    for kw, name in cfg.get("browser_services", {}).items():
        if kw in low:
            return name

    # ブラウザ接尾辞を除去
    t = title
    for suf in cfg.get("browser_title_suffixes", []):
        if t.endswith(suf):
            t = t[: -len(suf)]
            break
    t = t.strip()
    parts = [p.strip() for p in re.split(r"\s+[-|]\s+", t) if p.strip()]
    if not parts:
        return "(その他)"
    # 多くのサイトは "ページ名 - サイト名" 形式なので末尾をサイト名とみなす
    return parts[-1] if len(parts) > 1 else "(その他)"


# ---------------------------------------------------------------------------
# ディレクトリ集約
# ---------------------------------------------------------------------------
@dataclass
class DirNode:
    path: str             # 表示用ディレクトリパス
    seconds: float        # この枝に集約された合計秒
    file_count: int       # 配下の実ファイル数
    depth: int            # ルートからの分岐深さ(表示インデント用)


def aggregate_directories(path_durations: list[tuple[str, float]]) -> list[DirNode]:
    """フルパス->秒のリストを「分岐ディレクトリ」単位に集約して返す。

    仕様(ユーザー例):
      ・複数ファイルが分岐する最初の共通祖先を 1 つの集約ノードにする。
      ・例) Seq/SznA/Ep03/... と Seq/SznA/Ep05/... と Assets/CHR/... の 3 ファイル
            -> MM-SA(Seq と Assets が分岐する点)が最上位の集約点。
            -> その下で Ep03 と Ep05 が分岐する Seq/SznA が次の集約点。
      単一の子しか持たない中間ディレクトリ(チェーン)は畳んで、
      「枝分かれする所」だけをノードとして返す。各ファイルは葉ノード。

    返り値は seconds 降順。depth でインデント表現できる。
    """
    items = []
    for path, sec in path_durations:
        comps = split_components(path)
        if comps:
            items.append((comps, sec))
    if not items:
        return []

    nodes: list[DirNode] = []
    _collapse(items, prefix=[], depth=0, out=nodes)
    nodes.sort(key=lambda n: n.seconds, reverse=True)
    return nodes


def _collapse(items: list[tuple[list[str], float]], prefix: list[str],
              depth: int, out: list[DirNode]) -> None:
    """単一子チェーンを畳みながら、分岐点をノードとして out に積む(再帰)。"""
    # 単一子のチェーンを一気に下る
    while True:
        children = {}
        leaves = 0.0
        for comps, sec in items:
            if len(comps) <= 1:
                leaves += sec
            else:
                children.setdefault(comps[0], []).append((comps[1:], sec))

        total = sum(sec for _, sec in items)

        # 全部が葉(これ以上ディレクトリが無い)場合: 親ディレクトリをノード化して終了
        if not children:
            out.append(DirNode(path=_join(prefix) if prefix else "(不明)",
                               seconds=total, file_count=len(items), depth=depth))
            return

        # 子ディレクトリが 1 種類だけ かつ 葉が無い -> チェーンなので畳んで下る
        if len(children) == 1 and leaves == 0.0:
            (only_key, only_items), = children.items()
            prefix = prefix + [only_key]
            items = only_items
            continue
        break

    # ここは分岐点(子ディレクトリが複数、または直下ファイルと混在)
    file_count = sum(1 for comps, _ in items)
    out.append(DirNode(path=_join(prefix) if prefix else "(ルート)",
                       seconds=sum(s for _, s in items),
                       file_count=file_count, depth=depth))

    # 各子ディレクトリを秒の大きい順に再帰集約
    ordered = sorted(children.items(),
                     key=lambda kv: sum(s for _, s in kv[1]), reverse=True)
    for key, child_items in ordered:
        _collapse(child_items, prefix + [key], depth + 1, out)
