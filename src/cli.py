from __future__ import annotations

import argparse
import asyncio

from src.config import Settings
from src.decision_rag import DecisionRagEngine


async def run_query(query: str, mode: str) -> None:
    settings = Settings.load()
    engine = DecisionRagEngine(settings)
    res = await engine.query(query, mode=mode)  # type: ignore[arg-type]
    print(f"[{res.route}] ({res.elapsed_ms:.1f} ms, used_llm={res.used_llm})")
    print("-" * 60)
    print(res.answer)


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI test runner for LET IT DIE Decision RAG")
    parser.add_argument("query", help="Search query (Japanese or English)")
    parser.add_argument("--mode", choices=["auto", "fast", "ai"], default="auto")
    args = parser.parse_args()
    asyncio.run(run_query(args.query, args.mode))


if __name__ == "__main__":
    main()
