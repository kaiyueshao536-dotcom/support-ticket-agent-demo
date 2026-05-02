from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KB_DIR = DATA_DIR / "kb"
INDEX_PATH = DATA_DIR / "vector_index.json"
DB_PATH = DATA_DIR / "tickets.sqlite3"


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or None
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4.1-mini")
    embed_model: str = os.getenv("EMBED_MODEL", "text-embedding-3-small")
    auto_reply_threshold: float = float(os.getenv("AUTO_REPLY_THRESHOLD", "0.72"))
    mock_llm: bool = os.getenv("MOCK_LLM", "0") == "1"
    top_k: int = int(os.getenv("TOP_K", "4"))


settings = Settings()
