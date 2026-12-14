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


WEEKDAY_MAP: dict[str, str] = {
    "MON": "月",
    "TUE": "火",
    "WED": "水",
    "THU": "木",
    "FRI": "金",
    "SAT": "土",
    "SUN": "日",
    "ALL": "毎日",
}

UI_TERM_MAP: dict[str, str] = {
    "1-Star Materials ★": "★1素材",
    "2-Star Materials ★★": "★2素材",
    "3-Star Materials ★★★": "★3素材",
    "4-Star Materials ★★★★": "★4素材",
    "5-Star Materials ★★★★★": "★5素材",
    "Fibers": "繊維素材",
    "Scratch Metal ★": "スクラッチメタル ★1",
    "Bullet Metal ★★": "バレットメタル ★2",
    "Hovering Metal ★★★": "ホバリングメタル ★3",
    "Bone Metal ★★★★": "ボーンメタル ★4",
    "Reversal Metal ★★★★★": "リバーサルメタル ★5",
    "Blue Faction Metals ★": "青勢力メタル",
    "Green Faction Metals ★★": "緑勢力メタル",
    "Black Faction Metals ★★★": "黒勢力メタル",
    "Red Faction Metals ★★★★": "赤勢力メタル",
    "Kill Coins": "キルコイン (KC)",
    "SPLithium": "SPL (スピリチウム)",
    "Dexterity": "必要DEX",
    "Strength": "必要STR",
    "Vitality": "必要VIT",
    "Stamina": "必要STM",
    "ATK": "攻撃力 (ATK)",
    "DEF": "防御力 (DEF)",
    "DRB": "耐久値 (DRB)",
}


def build_reverse_aliases(aliases: dict[str, str]) -> dict[str, str]:
    """Build English -> readable Japanese label map, preferring descriptive names over short codes."""
    rev: dict[str, str] = {}
    for ja, en in aliases.items():
        # Skip ultra-short codes like 'D赤', 'U10', '★1鉄' if a more descriptive Japanese name exists
        is_short_code = bool(re.match(r"^[★☆DWCM][0-9青緑黒赤紫オ白プ]", ja)) or ja.isascii()
        existing = rev.get(en)
        if existing is None or (not is_short_code and len(ja) > len(existing)):
            rev[en] = ja
        elif existing is not None and re.match(r"^[★☆DWCM]", existing) and not is_short_code:
            rev[en] = ja
    return rev


def translate_known_terms(text: str, aliases: dict[str, str] | None = None) -> str:
    """Translate known English game terms, materials, and weekdays into Japanese deterministically."""
    out = text
    for en, ja in sorted(UI_TERM_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        out = out.replace(en, ja)

    rev = build_reverse_aliases(aliases or BUILTIN_ALIASES)
    replacements = {en: f"{ja} ({en})" for en, ja in rev.items() if ja != en}
    if replacements:
        # Single-pass replacement (longest-first) so nested terms like 'Iron' inside 'Mass of Iron Bolts' aren't double-replaced
        pattern = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in sorted(replacements, key=len, reverse=True)) + r")\b"
        )
        out = pattern.sub(lambda m: replacements[m.group(1)], out)

    for en_day, ja_day in WEEKDAY_MAP.items():
        out = re.sub(rf"\b{en_day}\b", ja_day, out)
    return out
