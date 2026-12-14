from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

# Built-in Japanese <-> English glossary for Let It Die terms.
# Users can extend this via data/aliases.json without editing code.
BUILTIN_ALIASES: dict[str, str] = {
    # Forcemen & Bosses
    "白鋼": "White Steel",
    "ホワイトスチール": "White Steel",
    "赤ナパーム": "Red Napalm",
    "レッドナパーム": "Red Napalm",
    "黒雷": "Black Thunder",
    "ブラックサンダー": "Black Thunder",
    "ペイルウィンド": "Pale Wind",
    "ペイルウインド": "Pale Wind",
    "ジャッカル": "Jackals",
    "タロウ": "Taro Gunkanyama",
    "大貫": "Max Sharp",
    "マックス": "Max Sharp",
    "ジャクソン": "Colonel Jackson",
    "クロウリー": "Crowley",
    "テングク": "Tengoku",
    "天国": "Tengoku",
    # Shops / NPCs / Mechanics
    "逆噴射": "Gyaku-Funsha",
    "ギャクフンシャ": "Gyaku-Funsha",
    "ヘルニア": "Hernia",
    "きのこ": "Mushrooms",
    "キノコ": "Mushrooms",
    "デカール": "Skill Decals",
    "スキルデカール": "Skill Decals",
    "ファイター": "Fighters",
    "設計図": "Blueprints",
    "ブループリント": "Blueprints",
    "遠征": "Expeditions",
    "東京デスメトロ": "Tokyo Death Metro",
    "TDM": "Tokyo Death Metro",
    # Popular Weapons & Armor
    "マチェーテ": "Machete",
    "アイアン": "Iron",
    "デスバーナー": "Death Burner Iron",
    "カマス": "KAMAS",
    "アサルトライフル": "Assault Rifle",
    "フレイル": "Flail",
    "ボーリング": "Bowling Stomper",
    "ピッチングマシン": "Pitching Machine",
    "マグナム": "Magnum",
    "刀": "Katana",
    "カタナ": "Katana",
    "セイバー": "Saber",
    "ネイルガン": "Nail Gun",
    "火炎放射": "Flamethrower",
    "フレームワンド": "Flame Wand",
    "ナイトレイダー": "Night Scout",
    "ナイトスカウト": "Night Scout",
    "ソードダンサー": "Sword Dancer",
    "ライオット": "Violent Grinder",
    # Factions & Metals
    "ウォーアンサンブル赤": "War Ensemble Red Metal",
    "ウォー赤": "War Ensemble Red Metal",
    "ウォ赤": "War Ensemble Red Metal",
    "ウォーアンサンブル黒": "War Ensemble Black Metal",
    "ウォー黒": "War Ensemble Black Metal",
    "ウォーアンサンブル青": "War Ensemble Blue Metal",
    "ウォーアンサンブル緑": "War Ensemble Green Metal",
    "ウォーアンサンブル紫": "War Ensemble Purple Metal",
    "ウォーアンサンブルプラチナ": "War Ensemble Platinum Metal",
    "DOD赤": "D.O.D. ARMS Red Metal",
    "DOD黒": "D.O.D. ARMS Black Metal",
    "キャンドルウルフ赤": "Candle Wolf Red Metal",
    "キャンドルウルフ黒": "Candle Wolf Black Metal",
    "ミルク赤": "M.I.L.K. Red Metal",
    "ミルク黒": "M.I.L.K. Black Metal",
    "純鉄": "Ultra-pure Iron",
    "特殊鋼": "Special Steel",
    "アルミニウム9048": "Aluminum Alloy 9048",
    "ブラックメタル": "Black Metal",
    "黒鉄": "Black Metal",
    "レッドメタル": "Red Metal",
    "赤鉄": "Red Metal",
    "パープルメタル": "Purple Metal",
    "紫鉄": "Purple Metal",
    "グリーンメタル": "Green Metal",
    "緑鉄": "Green Metal",
    "ブルーメタル": "Blue Metal",
    "青鉄": "Blue Metal",
    "プラチナメタル": "Platinum Metal",
    "DO": "D.O.D. ARMS",
    "DOD": "D.O.D. ARMS",
    "ウォーアンサンブル": "WAR ENSEMBLE",
    "キャンドルウルフ": "CANDLE WOLF",
    "ミルク": "M.I.L.K.",
}


def load_aliases(aliases_path: Path | None = None) -> dict[str, str]:
    merged = dict(BUILTIN_ALIASES)
    if aliases_path and aliases_path.exists():
        try:
            custom = json.loads(aliases_path.read_text(encoding="utf-8"))
            if isinstance(custom, dict):
                for k, v in custom.items():
                    if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                        merged[k.strip()] = v.strip()
        except (OSError, json.JSONDecodeError):
            pass
    return merged


def normalize_text(text: str) -> str:
    """Normalize fullwidth chars (＋２ -> +2, ２４ｆ -> 24f) and star symbols (☆/星 -> ★)."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("☆", "★")
    normalized = re.sub(r"星\s*([1-8])", r"★\1", normalized)
    return normalized


def expand_query(query: str, aliases: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Return (expanded_english_query, matched_canonical_terms)."""
    active_aliases = aliases if aliases is not None else BUILTIN_ALIASES
    matched_terms: list[str] = []
    expanded = normalize_text(query).strip()

    # Sort longest-first to avoid partial matches shadowing longer phrases.
    for ja_term, en_term in sorted(active_aliases.items(), key=lambda x: len(x[0]), reverse=True):
        if ja_term.lower() in expanded.lower():
            if en_term not in matched_terms:
                matched_terms.append(en_term)
            expanded = re.sub(re.escape(ja_term), f" {en_term} ", expanded, flags=re.IGNORECASE)

    # Collapse whitespace
    expanded = re.sub(r"\s+", " ", expanded).strip()
    return expanded, matched_terms


def extract_search_tokens(text: str) -> list[str]:
    """Extract alphanumeric/FTS-safe tokens from expanded query."""
    # Keep ASCII words/numbers and hyphenated terms
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']*", text)
    seen: set[str] = set()
    unique: list[str] = []
    stop_words = {"the", "a", "an", "of", "in", "on", "to", "for", "is", "are", "how", "what", "where", "which"}
    for tok in tokens:
        low = tok.lower()
        if low in stop_words or len(low) < 2:
            continue
        if low not in seen:
            seen.add(low)
            unique.append(tok)
    return unique
