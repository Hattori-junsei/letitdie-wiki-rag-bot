from __future__ import annotations

import re
import sqlite3

from src.glossary import normalize_text, translate_known_terms

TIER_PATTERNS = (
    re.compile(r"第\s*([1-4])\s*段階"),
    re.compile(r"\bT(?:ier)?\s*([1-4])\b", re.IGNORECASE),
    re.compile(r"([1-4])\s*段階"),
)
PLUS_PATTERN = re.compile(r"\+\s*([0-9]{1,2})\b")
FLOOR_PATTERN = re.compile(r"\b(\d{1,3})\s*(?:F|階)(?![A-Za-z0-9])", re.IGNORECASE)
STAR_ONLY_PATTERN = re.compile(r"^★\s*([1-6])\s*(?:素材|マテリアル)?$")

STAR_MATERIAL_TABLE: dict[int, list[tuple[str, str]]] = {
    1: [
        ("鉄", "Iron Scraps"),
        ("アルミ", "Aluminum Scraps"),
        ("銅", "Clump of Copper Scraps"),
        ("木", "Veneer Plank"),
        ("油", "Waste Oil"),
        ("繊維", "Cotton"),
    ],
    2: [
        ("鉄", "Wire Mountain"),
        ("アルミ", "Aluminum Can"),
        ("銅", "Piece of Broken Copperware"),
        ("木", "MDF"),
        ("油", "Vegetable Oil"),
        ("繊維", "Hemp"),
    ],
    3: [
        ("鉄", "Mass of Iron Bolts"),
        ("アルミ", "Aluminum Engine Part"),
        ("銅", "Copper Wire Mountain"),
        ("木", "Rosewood"),
        ("油", "Crude Oil"),
        ("繊維", "Leather"),
    ],
    4: [
        ("鉄", "Steel"),
        ("アルミ", "Pure Aluminum"),
        ("銅", "Pure Copper"),
        ("木", "Walnut"),
        ("油", "Mineral Oil"),
        ("繊維", "Wool"),
    ],
    5: [
        ("鉄", "Ultra-pure Iron"),
        ("アルミ", "Aluminum Alloy 7075"),
        ("銅", "Oxygen-free Copper"),
        ("木", "Mahogany"),
        ("油", "Chemo-synthesized Oil"),
        ("繊維", "Silk"),
    ],
    6: [
        ("鉄", "Special Steel"),
        ("アルミ", "Aluminum Alloy 9048"),
        ("銅", "Beryllium Copper"),
        ("木", "Hinoki Cypress"),
        ("油", "Biofuel"),
        ("繊維", "Carbon Fiber"),
    ],
}


def parse_star_only(query: str) -> int | None:
    norm = normalize_text(query).strip()
    m = STAR_ONLY_PATTERN.match(norm)
    return int(m.group(1)) if m else None


def extract_star_tier_materials(conn: sqlite3.Connection, star: int) -> str | None:
    items = STAR_MATERIAL_TABLE.get(star)
    if not items:
        return None
    lines = [f"**★{star} R&D素材一覧**", ""]
    for ja_cat, en_title in items:
        row = conn.execute("SELECT url FROM pages WHERE lower(title) = lower(?)", (en_title,)).fetchone()
        url = row["url"] if row else f"https://letitdie.wiki.gg/wiki/{en_title.replace(' ', '_')}"
        lines.append(f"- **{ja_cat}**: {en_title} — <{url}>")
    return "\n".join(lines)


def parse_tier_and_plus(query: str) -> tuple[int | None, int | None]:
    norm = normalize_text(query)
    tier: int | None = None
    for pat in TIER_PATTERNS:
        m = pat.search(norm)
        if m:
            tier = int(m.group(1))
            break
    plus: int | None = None
    m_plus = PLUS_PATTERN.search(norm)
    if m_plus:
        plus = int(m_plus.group(1))
    return tier, plus


def parse_floor_number(query: str) -> int | None:
    norm = normalize_text(query)
    m = FLOOR_PATTERN.search(norm)
    return int(m.group(1)) if m else None


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    return [c.strip() for c in stripped[1:-1].split("|")]


def extract_gyakufunsha_floor(
    conn: sqlite3.Connection,
    floor_num: int,
    aliases: dict[str, str] | None = None,
) -> str | None:
    row = conn.execute("SELECT url, markdown FROM pages WHERE title = 'Gyaku-Funsha'").fetchone()
    if not row:
        return None
    md = row["markdown"]
    url = row["url"]
    floor_tag = f"{floor_num}F"

    # 1. Parse schedule from Locating Gyakufunsha
    schedule_lines: list[str] = []
    lines = md.splitlines()
    for i, line in enumerate(lines):
        cells = _split_md_row(line)
        if len(cells) >= 7 and cells[0].upper() == floor_tag:
            # Find header row above
            days = ["MON", "TUE/SAT", "WED/SUN", "THU", "FRI"]
            active_days = [days[idx] for idx in range(min(5, len(cells) - 2)) if "✓" in cells[idx + 2]]
            floor_name = cells[1]
            schedule_lines.append(f"- **場所**: {floor_tag} {floor_name}")
            schedule_lines.append(f"- **出現曜日**: {', '.join(active_days) if active_days else '要確認'}")

    # 2. Parse Items and Prices matrix
    key_map: dict[str, str] = {}
    stock_items: list[str] = []
    in_items_table = False
    floor_cols: list[tuple[int, str]] = []

    for line in lines:
        cells = _split_md_row(line)
        if not cells:
            if in_items_table and floor_cols:
                break
            continue

        # Collect Key descriptions (e.g., "3-Star Materials ★★★ :" -> "Mass of Iron Bolts, ...")
        if len(cells) >= 2 and cells[0].endswith(":") and "Material" in cells[0] or cells[0] == "Fibers:":
            key_label = cells[0].rstrip(":").strip()
            key_map[key_label] = cells[1]

        # Detect Shop Floor header row: | 3F ★ | 5F | ... | 24F | ...
        if any(c.startswith("3F") for c in cells) and any(c.startswith("24F") for c in cells):
            in_items_table = True
            # Note: Item and Price columns are cols 0 and 1 in data rows, while this subheader puts floors starting at col 0!
            # Determine offset by checking if col 0 is "3F ★" (offset = 2 for Item, Price)
            offset = 2 if cells[0].startswith("3F") else 0
            floor_cols = [
                (idx + offset, c)
                for idx, c in enumerate(cells)
                if re.match(rf"^{floor_num}F(?:\b|\s|★|$)", c.strip())
            ]
            continue

        if in_items_table and floor_cols:
            if set("".join(cells)) <= {"-", " "}:
                continue
            item_name = cells[0]
            price = cells[1] if len(cells) > 1 else ""
            for col_idx, col_label in floor_cols:
                if col_idx < len(cells) and "✓" in cells[col_idx]:
                    detail = key_map.get(item_name, "")
                    entry = f"- **{item_name}** ({price} KC)" if price.isdigit() else f"- **{item_name}**"
                    if detail:
                        entry += f"\n  └ {detail}"
                    if len(floor_cols) > 1:
                        entry = f"[{col_label}] " + entry
                    stock_items.append(entry)

    if not schedule_lines and not stock_items:
        return (
            f"**{floor_tag}** は逆噴射（Gyaku-Funsha）の出現フロア一覧に見つかりませんでした。\n"
            "主な出現フロア: 3F OMOKI, 5F, 7F, 9F, 14F, 17F, 24F MORIBA, 27F YUKIYOSHI, 29F, 30F, 33F UCHINOBU, 39F HARATSUKA\n"
            f"<{url}>"
        )

    out = [f"**逆噴射 (Gyaku-Funsha) — {floor_tag} 販売情報**", f"<{url}>", ""]
    if schedule_lines:
        out.extend(translate_known_terms(line, aliases) for line in schedule_lines)
        out.append("")
    if stock_items:
        out.append("**販売素材・アイテム**")
        out.extend(translate_known_terms(item, aliases) for item in stock_items[:15])
    else:
        out.append("該当フロアの販売アイテム行が見つかりませんでした。")
    return "\n".join(out)


def extract_equipment_upgrade(
    conn: sqlite3.Connection,
    page_title: str,
    tier: int | None,
    plus: int | None,
    aliases: dict[str, str] | None = None,
) -> str | None:
    row = conn.execute("SELECT url, markdown FROM pages WHERE title = ?", (page_title,)).fetchone()
    if not row:
        return None
    md = row["markdown"]
    url = row["url"]

    # Split markdown into table blocks containing "Total Materials"
    tables = [b for b in md.split("\n\n") if "Total Materials" in b and "| LV" in b]
    if not tables:
        return None

    # Pick requested tier (1-indexed), or last matching if tier is None
    target_idx = (tier - 1) if tier is not None else 0
    if target_idx < 0 or target_idx >= len(tables):
        target_idx = min(max(target_idx, 0), len(tables) - 1)
    table_block = tables[target_idx]

    rows = [_split_md_row(line) for line in table_block.splitlines()]
    rows = [r for r in rows if r and not all(set(c) <= {"-", " "} for c in r)]
    if len(rows) < 3:
        return None

    variant_name = rows[0][0]
    header_row = next((r for r in rows if r and r[0] == "LV"), None)
    if not header_row:
        return None

    target_lv = f"+{plus}" if plus is not None else "+0"
    data_row = next((r for r in rows if r and r[0] == target_lv), None)
    if not data_row:
        return None

    pairs: list[str] = []
    for col_idx in range(1, min(len(header_row), len(data_row))):
        val = data_row[col_idx].strip()
        if not val:
            continue
        col_name = translate_known_terms(header_row[col_idx].strip() or f"素材{col_idx}", aliases)
        pairs.append(f"- **{col_name}**: {val}")

    tier_label = f"第{tier}段階" if tier is not None else "開発データ"
    out = [
        f"**{page_title} — {variant_name} ({tier_label} {target_lv})**",
        f"<{url}>",
        "",
        *pairs,
    ]
    return "\n".join(out)
