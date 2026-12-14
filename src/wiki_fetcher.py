from __future__ import annotations

import argparse
import asyncio
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup, Tag

WIKI_API_URL = "https://letitdie.wiki.gg/api.php"
WIKI_BASE_URL = "https://letitdie.wiki.gg/wiki/"
USER_AGENT = "LetItDiePersonalRAG/1.0 (local personal search tool)"

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS pages (
    title TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    categories TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    markdown TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_title TEXT NOT NULL,
    section_title TEXT NOT NULL,
    content TEXT NOT NULL,
    has_table INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (page_title) REFERENCES pages(title) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_page_title ON chunks(page_title);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    page_title,
    section_title,
    content,
    content='chunks',
    content_rowid='id',
    tokenize='porter unicode61'
);

CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, page_title, section_title, content)
    VALUES (new.id, new.page_title, new.section_title, new.content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, page_title, section_title, content)
    VALUES ('delete', old.id, old.page_title, old.section_title, old.content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, page_title, section_title, content)
    VALUES ('delete', old.id, old.page_title, old.section_title, old.content);
    INSERT INTO chunks_fts(rowid, page_title, section_title, content)
    VALUES (new.id, new.page_title, new.section_title, new.content);
END;
"""


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(SCHEMA_SQL)
    return conn


def _clean_text(text: str) -> str:
    text = re.sub(r"\[\s*edit\s*\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _cell_text(cell: Tag) -> str:
    txt = _clean_text(cell.get_text(" ", strip=True))
    if txt:
        return txt.replace("|", "\\|")
    # Preserve icon-only headers/cells (e.g. weapon upgrade material icons, DEX/STR, SPLithium, KC)
    labels: list[str] = []
    for a in cell.find_all("a"):
        title = (a.get("title") or "").strip()
        if title and title not in labels:
            labels.append(title)
    if not labels:
        for img in cell.find_all("img"):
            alt = (img.get("alt") or img.get("title") or "").strip()
            alt = re.sub(r"\.(png|jpg|jpeg|webp|gif)$", "", alt, flags=re.IGNORECASE)
            if alt and alt not in labels:
                labels.append(alt)
    return " / ".join(labels).replace("|", "\\|")


def _table_to_markdown(table: Tag) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        row = [_cell_text(cell) for cell in cells]
        if any(row):
            rows.append(row)
    if not rows:
        return ""

    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, sep, *body])


def html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    root = soup.find(class_="mw-parser-output") or soup

    # Remove noise elements
    for selector in (
        ".mw-editsection",
        "#toc",
        ".toc",
        ".navbox",
        ".vertical-navbox",
        "script",
        "style",
        "sup.reference",
        ".noprint",
    ):
        for el in root.select(selector):
            el.decompose()

    blocks: list[str] = []
    for child in root.children:
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in {"h2", "h3", "h4"}:
            heading = _clean_text(child.get_text(" ", strip=True))
            if heading and heading.lower() not in {"contents", "navigation menu"}:
                level = "#" * int(name[1])
                blocks.append(f"{level} {heading}")
        elif name == "p":
            txt = _clean_text(child.get_text(" ", strip=True))
            if txt:
                blocks.append(txt)
        elif name in {"ul", "ol"}:
            items = []
            for li in child.find_all("li", recursive=False):
                txt = _clean_text(li.get_text(" ", strip=True))
                if txt:
                    items.append(f"- {txt}")
            if items:
                blocks.append("\n".join(items))
        elif name == "table":
            md_table = _table_to_markdown(child)
            if md_table:
                blocks.append(md_table)
        elif name == "div":
            # Handle tables or paragraphs wrapped in div containers
            for table in child.find_all("table"):
                md_table = _table_to_markdown(table)
                if md_table:
                    blocks.append(md_table)
            if not child.find("table"):
                txt = _clean_text(child.get_text(" ", strip=True))
                if len(txt) > 25:
                    blocks.append(txt)

    return "\n\n".join(blocks).strip()


def split_markdown_into_chunks(
    page_title: str,
    markdown: str,
    max_chars: int = 1400,
) -> list[tuple[str, str, int]]:
    """Split markdown into (section_title, content, has_table) tuples."""
    if not markdown:
        return []

    sections: list[tuple[str, list[str]]] = []
    current_section = "Overview"
    current_lines: list[str] = []

    for block in markdown.split("\n\n"):
        if re.match(r"^#{2,4}\s+", block):
            if current_lines:
                sections.append((current_section, current_lines))
            current_section = re.sub(r"^#{2,4}\s+", "", block).strip()
            current_lines = []
        else:
            current_lines.append(block)

    if current_lines:
        sections.append((current_section, current_lines))

    chunks: list[tuple[str, str, int]] = []
    for sec_title, sec_blocks in sections:
        buf: list[str] = []
        buf_len = 0
        for blk in sec_blocks:
            if buf and buf_len + len(blk) + 2 > max_chars:
                joined = "\n\n".join(buf)
                has_table = 1 if "\n| ---" in joined or joined.startswith("| ") else 0
                chunks.append((sec_title, joined, has_table))
                buf = [blk]
                buf_len = len(blk)
            else:
                buf.append(blk)
                buf_len += len(blk) + 2
        if buf:
            joined = "\n\n".join(buf)
            has_table = 1 if "\n| ---" in joined or joined.startswith("| ") else 0
            chunks.append((sec_title, joined, has_table))

    if not chunks:
        chunks.append(("Overview", markdown[:max_chars], 0))
    return chunks


def upsert_page(
    conn: sqlite3.Connection,
    title: str,
    markdown: str,
    categories: Iterable[str] = (),
    url: str | None = None,
) -> None:
    page_url = url or f"{WIKI_BASE_URL}{quote(title.replace(' ', '_'))}"
    cats_json = json.dumps(list(categories), ensure_ascii=False)
    first_para = next((b for b in markdown.split("\n\n") if not b.startswith("#") and not b.startswith("|")), "")
    summary = first_para[:400]
    now = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        INSERT INTO pages (title, url, categories, summary, markdown, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(title) DO UPDATE SET
            url=excluded.url,
            categories=excluded.categories,
            summary=excluded.summary,
            markdown=excluded.markdown,
            updated_at=excluded.updated_at
        """,
        (title, page_url, cats_json, summary, markdown, now),
    )
    conn.execute("DELETE FROM chunks WHERE page_title = ?", (title,))
    for sec_title, content, has_table in split_markdown_into_chunks(title, markdown):
        conn.execute(
            "INSERT INTO chunks (page_title, section_title, content, has_table) VALUES (?, ?, ?, ?)",
            (title, sec_title, content, has_table),
        )


async def fetch_all_page_titles(client: httpx.AsyncClient, limit: int | None = None) -> list[str]:
    titles: list[str] = []
    apcontinue: str | None = None

    while True:
        params: dict[str, str | int] = {
            "action": "query",
            "list": "allpages",
            "apnamespace": 0,
            "apfilterredir": "nonredirects",
            "aplimit": 500,
            "format": "json",
        }
        if apcontinue:
            params["apcontinue"] = apcontinue

        resp = await client.get(WIKI_API_URL, params=params)
        resp.raise_for_status()
        data = resp.json()
        batch = [p["title"] for p in data.get("query", {}).get("allpages", [])]
        titles.extend(batch)

        if limit is not None and len(titles) >= limit:
            return titles[:limit]

        apcontinue = data.get("continue", {}).get("apcontinue")
        if not apcontinue:
            break
        await asyncio.sleep(0.2)

    return titles


async def fetch_and_parse_page(client: httpx.AsyncClient, title: str) -> tuple[str, list[str]] | None:
    params = {
        "action": "parse",
        "page": title,
        "prop": "text|categories",
        "redirects": 1,
        "format": "json",
    }
    resp = await client.get(WIKI_API_URL, params=params)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data or "parse" not in data:
        return None
    parse = data["parse"]
    html = parse.get("text", {}).get("*", "")
    cats = [c.get("*", "") for c in parse.get("categories", []) if "*" in c]
    md = html_to_markdown(html)
    return md, cats


async def sync_wiki(
    db_path: Path,
    limit: int | None = None,
    only_missing: bool = True,
    delay_seconds: float = 0.25,
) -> tuple[int, int]:
    conn = init_db(db_path)
    existing: set[str] = set()
    if only_missing:
        existing = {row[0] for row in conn.execute("SELECT title FROM pages").fetchall()}

    fetched = 0
    skipped = 0
    headers = {"User-Agent": USER_AGENT}
    async with httpx.AsyncClient(headers=headers, timeout=20.0, follow_redirects=True) as client:
        titles = await fetch_all_page_titles(client, limit=limit)
        total = len(titles)
        print(f"Discovered {total} pages on letitdie.wiki.gg")

        for idx, title in enumerate(titles, start=1):
            if only_missing and title in existing:
                skipped += 1
                continue
            try:
                parsed = await fetch_and_parse_page(client, title)
                if parsed:
                    md, cats = parsed
                    upsert_page(conn, title, md, categories=cats)
                    conn.commit()
                    fetched += 1
                    if fetched % 25 == 0 or idx == total:
                        print(f"[{idx}/{total}] Indexed {fetched} pages (skipped {skipped})")
            except Exception as exc:
                print(f"[{idx}/{total}] Failed '{title}': {exc}")
            await asyncio.sleep(delay_seconds)

    conn.close()
    return fetched, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and index letitdie.wiki.gg into SQLite FTS5")
    parser.add_argument("--db", type=Path, default=Path("data/letitdie_wiki.db"))
    parser.add_argument("--limit", type=int, default=None, help="Limit number of pages (useful for testing)")
    parser.add_argument("--refresh", action="store_true", help="Re-fetch pages even if already in DB")
    args = parser.parse_args()

    fetched, skipped = asyncio.run(
        sync_wiki(args.db, limit=args.limit, only_missing=not args.refresh)
    )
    print(f"Done. Fetched={fetched}, Skipped={skipped}, DB={args.db}")


if __name__ == "__main__":
    main()
