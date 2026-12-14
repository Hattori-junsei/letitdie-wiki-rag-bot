from __future__ import annotations

import logging
import time
from typing import Optional

import discord
from discord import app_commands

from src.config import Settings
from src.decision_rag import DecisionRagEngine, SearchMode

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("letitdie.bot")

MAX_QUERY_LEN = 300
EMBED_DESC_LIMIT = 3900

ROUTE_LABELS = {
    "EXACT_TABLE": "🎯 Exact Table Lookup (VRAM 0GB)",
    "DIRECT_LOOKUP": "⚡ Instant Lookup (VRAM 0GB)",
    "FTS_FAST": "⚡ FTS5 Fast Search (VRAM 0GB)",
    "LLM_RAG": "🤖 Decision RAG (Local LLM)",
    "QUERY_REWRITE_RAG": "🤖 Query-Rewrite RAG (Local LLM)",
    "FTS_FALLBACK": "⚠️ FTS5 Fallback (LLM Offline)",
    "NOT_FOUND": "🔍 Not Found",
    "NO_INDEX": "⚠️ Index Missing",
}


class LetItDieBot(discord.Client):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.settings = settings
        self.engine = DecisionRagEngine(settings)
        self.tree = app_commands.CommandTree(self)
        self._last_used: dict[int, float] = {}

    async def setup_hook(self) -> None:
        await self.tree.sync()
        logger.info("Synced slash commands.")

    def is_authorized(self, interaction: discord.Interaction) -> tuple[bool, str]:
        user_id = interaction.user.id
        guild_id = interaction.guild_id

        if self.settings.allowed_user_ids and user_id not in self.settings.allowed_user_ids:
            return False, "このBotを使用する権限がありません（許可リスト未登録）。"

        if self.settings.allowed_guild_ids:
            if guild_id is None:
                if not self.settings.allowed_user_ids:
                    return False, "許可されたサーバー内でのみ使用できます。"
            elif guild_id not in self.settings.allowed_guild_ids:
                return False, "このサーバーではBotの使用が許可されていません。"

        now = time.monotonic()
        last = self._last_used.get(user_id, 0.0)
        wait = self.settings.rate_limit_seconds - (now - last)
        if wait > 0:
            return False, f"連続実行制限中です。あと {wait:.1f} 秒待ってください。"

        self._last_used[user_id] = now
        return True, ""


def create_bot(settings: Settings) -> LetItDieBot:
    bot = LetItDieBot(settings)

    @bot.tree.command(name="lid", description="letitdie.wiki.gg を高速検索（日本語対応 / 省VRAM）")
    @app_commands.describe(
        query="調べたい武器・デカール・素材・ボス・質問（日本語/英語）",
        mode="検索モード: auto(自動判定) / fast(VRAM 0GB即答) / ai(LLM要約)",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="auto (VRAM 0GB: 高精度辞書・表抽出)", value="auto"),
            app_commands.Choice(name="fast (VRAM 0GB: 最速全文検索)", value="fast"),
            app_commands.Choice(name="ai (ローカルLLMで日本語要約)", value="ai"),
        ]
    )
    async def lid_command(
        interaction: discord.Interaction,
        query: str,
        mode: Optional[app_commands.Choice[str]] = None,
    ) -> None:
        ok, reason = bot.is_authorized(interaction)
        if not ok:
            await interaction.response.send_message(reason, ephemeral=True)
            return

        cleaned = query.strip()
        if not cleaned:
            await interaction.response.send_message("検索キーワードを入力してください。", ephemeral=True)
            return
        if len(cleaned) > MAX_QUERY_LEN:
            await interaction.response.send_message(
                f"クエリが長すぎます（最大 {MAX_QUERY_LEN} 文字）。",
                ephemeral=True,
            )
            return

        selected_mode: SearchMode = mode.value if mode else "auto"  # type: ignore[assignment]
        await interaction.response.defer(thinking=True)

        result = await bot.engine.query(cleaned, mode=selected_mode)
        desc = result.answer
        if len(desc) > EMBED_DESC_LIMIT:
            desc = desc[:EMBED_DESC_LIMIT] + "\n...(省略)"

        badge = ROUTE_LABELS.get(result.route, result.route)
        embed = discord.Embed(
            title=f"LET IT DIE Wiki: {cleaned[:80]}",
            description=desc,
            color=discord.Color.gold() if result.used_llm else discord.Color.teal(),
        )
        embed.set_footer(text=f"{badge} • {result.elapsed_ms:.0f} ms")
        await interaction.followup.send(embed=embed)

    @lid_command.autocomplete("query")
    async def lid_autocomplete(
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        # Avoid leaking titles to unauthorized users
        if bot.settings.allowed_user_ids and interaction.user.id not in bot.settings.allowed_user_ids:
            return []
        titles = bot.engine.autocomplete_titles(current, limit=20)
        return [app_commands.Choice(name=t[:100], value=t[:100]) for t in titles]

    @bot.tree.command(name="lid-status", description="WikiインデックスとローカルLLMの状態を表示")
    async def lid_status(interaction: discord.Interaction) -> None:
        ok, reason = bot.is_authorized(interaction)
        if not ok:
            await interaction.response.send_message(reason, ephemeral=True)
            return

        stats = bot.engine.get_stats()
        llm_ok, llm_msg = await bot.engine.check_ollama_health()
        embed = discord.Embed(
            title="LET IT DIE RAG Status",
            color=discord.Color.green() if stats["pages"] > 0 else discord.Color.orange(),
        )
        embed.add_field(name="Indexed Pages", value=str(stats["pages"]), inline=True)
        embed.add_field(name="Indexed Chunks", value=str(stats["chunks"]), inline=True)
        embed.add_field(name="Ollama LLM", value=llm_msg, inline=False)
        embed.add_field(name="Keep-Alive", value=settings.ollama_keep_alive, inline=True)
        embed.add_field(
            name="Whitelist",
            value=f"Users: {len(settings.allowed_user_ids)} / Guilds: {len(settings.allowed_guild_ids)}",
            inline=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    return bot


def main() -> None:
    settings = Settings.load()
    if not settings.discord_token:
        raise SystemExit("ERROR: DISCORD_TOKEN is not set in .env")
    if not settings.allowed_user_ids and not settings.allowed_guild_ids:
        logger.warning(
            "SECURITY WARNING: ALLOWED_USER_IDS and ALLOWED_GUILD_IDS are both empty. "
            "Set ALLOWED_USER_IDS in .env to restrict bot access to yourself."
        )

    bot = create_bot(settings)
    bot.run(settings.discord_token)


if __name__ == "__main__":
    main()
