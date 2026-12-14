from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _parse_id_set(raw: str | None) -> frozenset[int]:
    if not raw:
        return frozenset()
    result: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            result.add(int(part))
    return frozenset(result)


@dataclass(frozen=True)
class Settings:
    project_root: Path
    db_path: Path
    discord_token: str
    allowed_user_ids: frozenset[int]
    allowed_guild_ids: frozenset[int]
    rate_limit_seconds: float
    ollama_base_url: str
    ollama_model: str
    ollama_keep_alive: str
    ollama_timeout_seconds: float

    @classmethod
    def load(cls, env_file: Path | None = None) -> Settings:
        project_root = Path(__file__).resolve().parent.parent
        load_dotenv(env_file or (project_root / ".env"))

        raw_db = os.getenv("DB_PATH", "data/letitdie_wiki.db")
        db_path = Path(raw_db)
        if not db_path.is_absolute():
            db_path = project_root / db_path

        return cls(
            project_root=project_root,
            db_path=db_path,
            discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
            allowed_user_ids=_parse_id_set(os.getenv("ALLOWED_USER_IDS")),
            allowed_guild_ids=_parse_id_set(os.getenv("ALLOWED_GUILD_IDS")),
            rate_limit_seconds=float(os.getenv("RATE_LIMIT_SECONDS", "3.0")),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip(),
            ollama_keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "90s").strip(),
            ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "45.0")),
        )
