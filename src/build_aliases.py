from __future__ import annotations

import json
import sqlite3
from pathlib import Path

# Comprehensive Japanese <-> English Let It Die alias dictionary.
# Covers star-tier materials (★1-★6), faction metals, weapons, armor, bosses, shops, and slang.
GENERATED_ALIASES: dict[str, str] = {
    # ★1-★6 Iron (鉄)
    "★1鉄": "Iron Scraps",
    "鉄くず": "Iron Scraps",
    "★2鉄": "Wire Mountain",
    "ワイヤー山": "Wire Mountain",
    "★3鉄": "Mass of Iron Bolts",
    "ボルト": "Mass of Iron Bolts",
    "★4鉄": "Steel",
    "スチール": "Steel",
    "★5鉄": "Ultra-pure Iron",
    "純鉄": "Ultra-pure Iron",
    "超純鉄": "Ultra-pure Iron",
    "★6鉄": "Special Steel",
    "特殊鋼": "Special Steel",
    # ★1-★6 Aluminum (アルミ)
    "★1アルミ": "Aluminum Scraps",
    "アルミくず": "Aluminum Scraps",
    "★2アルミ": "Aluminum Can",
    "アルミ缶": "Aluminum Can",
    "★3アルミ": "Aluminum Engine Part",
    "エンジン": "Aluminum Engine Part",
    "★4アルミ": "Pure Aluminum",
    "純アルミ": "Pure Aluminum",
    "★5アルミ": "Aluminum Alloy 7075",
    "アルミ7075": "Aluminum Alloy 7075",
    "★6アルミ": "Aluminum Alloy 9048",
    "アルミ9048": "Aluminum Alloy 9048",
    "★7アルミ": "Aluminum Alloy 9050",
    "アルミ9050": "Aluminum Alloy 9050",
    # ★1-★6 Copper (銅)
    "★1銅": "Clump of Copper Scraps",
    "銅くず": "Clump of Copper Scraps",
    "★2銅": "Piece of Broken Copperware",
    "壊れた銅": "Piece of Broken Copperware",
    "★3銅": "Copper Wire Mountain",
    "銅ワイヤー": "Copper Wire Mountain",
    "★4銅": "Pure Copper",
    "純銅": "Pure Copper",
    "★5銅": "Oxygen-free Copper",
    "無酸素銅": "Oxygen-free Copper",
    "★6銅": "Beryllium Copper",
    "ベリリウム銅": "Beryllium Copper",
    # ★1-★6 Wood (木)
    "★1木": "Veneer Plank",
    "ベニヤ": "Veneer Plank",
    "ベニヤ板": "Veneer Plank",
    "★2木": "MDF",
    "★3木": "Rosewood",
    "ローズウッド": "Rosewood",
    "★4木": "Walnut",
    "ウォールナット": "Walnut",
    "★5木": "Mahogany",
    "マホガニー": "Mahogany",
    "★6木": "Walnut",
    "ヒノキ": "Hinoki Cypress",
    # ★1-★6 Oil (油)
    "★1油": "Waste Oil",
    "廃油": "Waste Oil",
    "★2油": "Vegetable Oil",
    "植物油": "Vegetable Oil",
    "★3油": "Crude Oil",
    "原油": "Crude Oil",
    "★4油": "Mineral Oil",
    "鉱物油": "Mineral Oil",
    "★5油": "Chemo-synthesized Oil",
    "化学合成油": "Chemo-synthesized Oil",
    "合成油": "Chemo-synthesized Oil",
    "★6油": "Biofuel",
    "バイオ燃料": "Biofuel",
    # ★1-★6 Cloth / Fiber (布・繊維)
    "★1布": "Cotton",
    "★1繊維": "Cotton",
    "コットン": "Cotton",
    "★2布": "Hemp",
    "★2繊維": "Hemp",
    "麻": "Hemp",
    "★3布": "Leather",
    "★3繊維": "Leather",
    "革": "Leather",
    "レザー": "Leather",
    "★4布": "Wool",
    "★4繊維": "Wool",
    "ウール": "Wool",
    "★5布": "Silk",
    "★5繊維": "Silk",
    "シルク": "Silk",
    "★6布": "Carbon Fiber",
    "★6繊維": "Carbon Fiber",
    "カーボンファイバー": "Carbon Fiber",
    # Faction Metals (D.O.D. / WE / CW / MILK)
    "DOD青": "D.O.D. ARMS Blue Metal",
    "DOD緑": "D.O.D. ARMS Green Metal",
    "DOD黒": "D.O.D. ARMS Black Metal",
    "DOD赤": "D.O.D. ARMS Red Metal",
    "DOD紫": "D.O.D. ARMS Purple Metal",
    "DODプラチナ": "D.O.D. ARMS Platinum Metal",
    "ウォー青": "War Ensemble Blue Metal",
    "ウォー緑": "War Ensemble Green Metal",
    "ウォー黒": "War Ensemble Black Metal",
    "ウォー赤": "War Ensemble Red Metal",
    "ウォー紫": "War Ensemble Purple Metal",
    "ウォーオレンジ": "War Ensemble Orange Metal",
    "ウォー白金": "War Ensemble Platinum Metal",
    "ウォープラチナ": "War Ensemble Platinum Metal",
    "キャンドル青": "Candle Wolf Blue Metal",
    "キャンドル緑": "Candle Wolf Green Metal",
    "キャンドル黒": "Candle Wolf Black Metal",
    "キャンドル赤": "Candle Wolf Red Metal",
    "キャンドル紫": "Candle Wolf Purple Metal",
    "キャンドルプラチナ": "Candle Wolf Platinum Metal",
    "ミルク青": "M.I.L.K. Blue Metal",
    "ミルク緑": "M.I.L.K. Green Metal",
    "ミルク黒": "M.I.L.K. Black Metal",
    "ミルク赤": "M.I.L.K. Red Metal",
    "ミルク紫": "M.I.L.K. Purple Metal",
    "ミルクプラチナ": "M.I.L.K. Platinum Metal",
    # Weapons
    "アサルト": "Assault Rifle",
    "アサルトライフル": "Assault Rifle",
    "カマス": "Assault Rifle",
    "KAMAS": "Assault Rifle",
    "マチェーテ": "Machete",
    "アイアン": "Iron",
    "デスバーナー": "Iron",
    "フレイル": "Flail",
    "ボーリング": "Bowling Stomper",
    "ピッチングマシン": "Pitching Machine",
    "マグナム": "Magnum",
    "カタナ": "Katana",
    "刀": "Katana",
    "ネイルガン": "Nail Gun",
    "火炎放射": "Flamethrower",
    "フレームワンド": "Flame Wand",
    "花火": "Fireworks Launcher",
    "ハンマー": "Hammer",
    "バズソー": "Buzzsaw Knuckle",
    "スピア": "Spear",
    "槍": "Spear",
    "スナイパー": "Sniper Rifle",
    "クロスボウ": "Crossbow",
    "ロケットランチャー": "Rocket Launcher",
    "ロケラン": "Rocket Launcher",
    "チェーンソー": "Motor Psycho",
    "バイク": "Motor Psycho",
    "鎌": "Executioner's Ride",
    "ヨーヨー": "Yo-Yo",
    # Armor Sets
    "ナイトレイダー": "Night Scout Set",
    "ナイトスカウト": "Night Scout Set",
    "ソードダンサー": "Sword Dancer Set",
    "ライオット": "Violent Grinder Set",
    "エグゾ": "Exo-Armor Set",
    "DIY": "DIY Attack Set",
    "アイアンイーグル": "Iron Eagle Set",
    "アイアンイーグルRE": "Iron Eagle RE Set",
}


def build_aliases_file(db_path: Path, out_path: Path) -> int:
    merged = dict(GENERATED_ALIASES)

    # Validate targets against actual DB page titles where possible
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        existing_titles = {r[0].lower(): r[0] for r in conn.execute("SELECT title FROM pages").fetchall()}
        conn.close()
        for k, v in list(merged.items()):
            canonical = existing_titles.get(v.lower())
            if canonical:
                merged[k] = canonical

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(merged)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    count = build_aliases_file(root / "data" / "letitdie_wiki.db", root / "data" / "aliases.json")
    print(f"Wrote {count} aliases to {root / 'data' / 'aliases.json'}")
