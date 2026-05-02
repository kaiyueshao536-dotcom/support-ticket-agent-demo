from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from openai import OpenAI

from .config import INDEX_PATH, KB_DIR, settings
from .schemas import RetrievedChunk


def chunk_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def read_kb_files(kb_dir: Path = KB_DIR) -> list[dict]:
    kb_dir.mkdir(parents=True, exist_ok=True)
    docs: list[dict] = []
    for path in sorted(kb_dir.glob("**/*.md")):
        raw = path.read_text(encoding="utf-8")
        title = raw.splitlines()[0].lstrip("# ").strip() if raw.splitlines() else path.stem
        for idx, chunk in enumerate(chunk_text(raw)):
            doc_id = hashlib.sha1(f"{path}:{idx}:{chunk[:50]}".encode("utf-8")).hexdigest()[:12]
            docs.append(
                {
                    "doc_id": doc_id,
                    "title": title,
                    "content": chunk,
                    "path": str(path.relative_to(kb_dir)),
                }
            )
    return docs


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _keyword_score(query: str, text: str) -> float:
    q_terms = set(re.findall(r"[\w\u4e00-\u9fff]+", query.lower()))
    if not q_terms:
        return 0.0
    t = text.lower()
    hits = sum(1 for term in q_terms if term in t)
    return hits / max(len(q_terms), 1)


@dataclass
class VectorStore:
    index_path: Path = INDEX_PATH

    def _client(self) -> OpenAI:
        return OpenAI(api_key=settings.openai_api_key)

    def build(self) -> int:
        docs = read_kb_files()
        if not docs:
            self.index_path.write_text(json.dumps([], ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        if settings.mock_llm or not settings.openai_api_key:
            # 本地演示模式：不生成 embeddings，检索时使用关键词匹配。
            for doc in docs:
                doc["embedding"] = []
        else:
            client = self._client()
            texts = [f"{doc['title']}\n{doc['content']}" for doc in docs]
            res = client.embeddings.create(model=settings.embed_model, input=texts)
            for doc, item in zip(docs, res.data):
                doc["embedding"] = item.embedding

        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
        return len(docs)

    def load(self) -> list[dict]:
        if not self.index_path.exists():
            self.build()
        raw = self.index_path.read_text(encoding="utf-8")
        return json.loads(raw) if raw.strip() else []

    def search(self, query: str, top_k: int | None = None) -> list[RetrievedChunk]:
        top_k = top_k or settings.top_k
        docs = self.load()
        if not docs:
            return []

        use_embedding = bool(settings.openai_api_key) and not settings.mock_llm and docs[0].get("embedding")
        scored: list[tuple[float, dict]] = []

        if use_embedding:
            client = self._client()
            q_emb = client.embeddings.create(model=settings.embed_model, input=query).data[0].embedding
            for doc in docs:
                score = _cosine(q_emb, doc.get("embedding", []))
                # 少量关键词分用于中文短问句补强。
                score = 0.85 * score + 0.15 * _keyword_score(query, f"{doc['title']} {doc['content']}")
                scored.append((score, doc))
        else:
            for doc in docs:
                score = _keyword_score(query, f"{doc['title']} {doc['content']}")
                scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            RetrievedChunk(
                doc_id=doc["doc_id"],
                title=doc["title"],
                content=doc["content"],
                score=round(float(score), 4),
                source=doc.get("path", "local_kb"),
            )
            for score, doc in scored[:top_k]
            if score > 0
        ]
