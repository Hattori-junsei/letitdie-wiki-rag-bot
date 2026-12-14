from __future__ import annotations

import asyncio
from pathlib import Path

from src.config import Settings
from src.decision_rag import DecisionRagEngine
from src.glossary import expand_query, extract_search_tokens
from src.wiki_fetcher import html_to_markdown, init_db, upsert_page


def _make_settings(db_path: Path) -> Settings:
    return Settings(
        project_root=db_path.parent,
        db_path=db_path,
        discord_token="dummy",
        allowed_user_ids=frozenset({12345}),
        allowed_guild_ids=frozenset(),
        rate_limit_seconds=1.0,
        ollama_base_url="http://127.0.0.1:11434",
        ollama_model="qwen2.5:3b",
        ollama_keep_alive="60s",
        ollama_timeout_seconds=5.0,
    )


def _seed_db(db_path: Path) -> None:
    conn = init_db(db_path)
    sample_html = """
    <div class="mw-parser-output">
      <p>White Steel is the first Forcemen boss found on 4F (Omoki / Yuki) on Wednesdays and Sundays.</p>
      <h2><span class="mw-headline">Drops</span><span class="mw-editsection">[edit]</span></h2>
      <table>
        <tr><th>Difficulty</th><th>Blueprint / Material</th></tr>
        <tr><td>Hard</td><td>44CE Metal</td></tr>
        <tr><td>Nightmare</td><td>Static Massager Blueprint</td></tr>
      </table>
    </div>
    """
    md = html_to_markdown(sample_html)
    upsert_page(conn, "White Steel", md, categories=["Forcemen"])
    conn.commit()
    conn.close()


def test_glossary_expansion() -> None:
    expanded, matched = expand_query("白鋼のドロップ")
    assert "White Steel" in matched
    assert "White Steel" in expanded
    tokens = extract_search_tokens(expanded)
    assert "White" in tokens and "Steel" in tokens


def test_html_to_markdown_preserves_tables() -> None:
    html = """
    <div class="mw-parser-output">
      <p>Test weapon.</p>
      <table><tr><th>Tier</th><th>Material</th></tr><tr><td>T4</td><td>Black Metal</td></tr></table>
    </div>
    """
    md = html_to_markdown(html)
    assert "| Tier | Material |" in md
    assert "| T4 | Black Metal |" in md


def test_direct_lookup_zero_vram(tmp_path: Path) -> None:
    db_path = tmp_path / "wiki.db"
    _seed_db(db_path)
    engine = DecisionRagEngine(_make_settings(db_path))

    res = asyncio.run(engine.query("白鋼", mode="fast"))
    assert res.route == "DIRECT_LOOKUP"
    assert not res.used_llm
    assert "White Steel" in res.answer
    assert "44CE Metal" in res.answer


def test_autocomplete_bilingual(tmp_path: Path) -> None:
    db_path = tmp_path / "wiki.db"
    _seed_db(db_path)
    engine = DecisionRagEngine(_make_settings(db_path))

    titles = engine.autocomplete_titles("白鋼")
    assert "White Steel" in titles


def test_llm_fallback_when_ollama_offline(tmp_path: Path) -> None:
    db_path = tmp_path / "wiki.db"
    _seed_db(db_path)
    settings = Settings(
        project_root=tmp_path,
        db_path=db_path,
        discord_token="dummy",
        allowed_user_ids=frozenset(),
        allowed_guild_ids=frozenset(),
        rate_limit_seconds=1.0,
        ollama_base_url="http://127.0.0.1:1",  # unreachable port
        ollama_model="qwen2.5:3b",
        ollama_keep_alive="60s",
        ollama_timeout_seconds=0.5,
    )
    engine = DecisionRagEngine(settings)
    res = asyncio.run(engine.query("白鋼のドロップは？", mode="ai"))
    assert res.route == "FTS_FALLBACK"
    assert not res.used_llm
    assert "White Steel" in res.answer


def test_star_material_normalization(tmp_path: Path) -> None:
    expanded, _ = expand_query("☆1油")
    assert "★1油" in expanded or "Waste Oil" in expanded
    expanded2, _ = expand_query("星1油")
    assert "★1油" in expanded2 or "Waste Oil" in expanded2


def test_star_tier_list_lookup(tmp_path: Path) -> None:
    db_path = tmp_path / "wiki.db"
    _seed_db(db_path)
    engine = DecisionRagEngine(_make_settings(db_path))
    res = asyncio.run(engine.query("星1素材", mode="auto"))
    assert res.route == "EXACT_TABLE"
    assert "Waste Oil" in res.answer
    assert "Iron Scraps" in res.answer


