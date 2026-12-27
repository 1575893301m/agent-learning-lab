"""Project 8: a small, framework-free RAG agent using NumPy and Ollama."""

from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np


OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/api").rstrip("/")
LLM_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "80"))
TOP_K = int(os.getenv("RAG_TOP_K", "3"))


@dataclass(frozen=True)
class Chunk:
    source: str
    index: int
    text: str


def clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("必须满足 chunk_size > 0 且 0 <= overlap < chunk_size")
    text = clean_text(text)
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


class SimpleVectorStore:
    """In-memory vector storage and a direct, hand-written cosine search."""
    # 这里只保存当前进程的数据；程序退出后需要重新索引文档。

    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.embeddings = np.empty((0, 0), dtype=np.float32)

    def add(self, chunk: Chunk, embedding: np.ndarray) -> None:
        vector = np.asarray(embedding, dtype=np.float32).reshape(-1)
        if vector.size == 0 or not np.isfinite(vector).all():
            raise ValueError("embedding 必须是非空且有限的向量")
        if self.embeddings.size and vector.size != self.embeddings.shape[1]:
            raise ValueError("embedding 维度与已有向量不一致")
        self.chunks.append(chunk)
        if self.embeddings.size == 0:
            self.embeddings = vector.reshape(1, -1)
        else:
            self.embeddings = np.vstack((self.embeddings, vector))

    @staticmethod
    def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        a = np.asarray(a, dtype=np.float32).reshape(-1)
        b = np.asarray(b, dtype=np.float32).reshape(-1)
        if a.shape != b.shape:
            raise ValueError("待比较向量维度不一致")
        denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
        if denominator == 0:
            return 0.0
        return float(np.dot(a, b) / denominator)

    def search(self, query: np.ndarray, top_k: int = TOP_K) -> list[tuple[float, Chunk]]:
        # 查询向量与每个文档块向量比较，分数越高表示方向越接近。
        if top_k <= 0:
            raise ValueError("top_k 必须大于 0")
        query = np.asarray(query, dtype=np.float32).reshape(-1)
        if self.embeddings.size == 0:
            return []
        if query.size != self.embeddings.shape[1]:
            raise ValueError("查询向量维度与知识库向量不一致")
        q_norm = float(np.linalg.norm(query))
        norms = np.linalg.norm(self.embeddings, axis=1)
        denominators = norms * q_norm
        dots = self.embeddings @ query
        scores = np.divide(dots, denominators, out=np.zeros_like(dots), where=denominators != 0)
        order = np.argsort(-scores, kind="stable")[:top_k]
        return [(float(scores[i]), self.chunks[int(i)]) for i in order]


class OllamaClient:
    def __init__(self, base_url: str = OLLAMA_BASE_URL, llm_model: str = LLM_MODEL, embed_model: str = EMBED_MODEL):
        self.base_url, self.llm_model, self.embed_model = base_url.rstrip("/"), llm_model, embed_model

    async def embedding(self, text: str) -> np.ndarray:
        # embedding 阶段负责“文本 → 向量”，不负责判断哪个片段最相关。
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(f"{self.base_url}/embed", json={"model": self.embed_model, "input": text})
            if response.status_code == 404:
                # Compatibility with older Ollama servers.
                response = await client.post(f"{self.base_url}/embeddings", json={"model": self.embed_model, "prompt": text})
            response.raise_for_status()
        payload = response.json()
        vector = payload.get("embeddings", [None])[0] if "embeddings" in payload else payload.get("embedding")
        if not isinstance(vector, list):
            raise RuntimeError("Ollama embedding 响应中没有向量")
        return np.asarray(vector, dtype=np.float32)

    async def chat(self, system: str, user: str) -> str:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self.base_url}/chat",
                json={"model": self.llm_model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "stream": False},
            )
            response.raise_for_status()
        try:
            return response.json()["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise RuntimeError("Ollama chat 响应缺少 message.content") from exc


class RAGAgent:
    def __init__(self, client: OllamaClient | None = None, top_k: int = TOP_K):
        self.client = client or OllamaClient()
        self.top_k = top_k
        self.vector_store = SimpleVectorStore()

    async def add_document(self, path: Path, *, base_dir: Path) -> int:
        base = base_dir.resolve()
        resolved = path.resolve()
        if not resolved.is_relative_to(base) or not resolved.is_file():
            raise PermissionError(f"文档不存在或超出知识库目录：{path}")
        text = await asyncio.to_thread(resolved.read_text, encoding="utf-8")
        chunks = split_text(text)
        relative_source = resolved.relative_to(base).as_posix()
        for index, text_chunk in enumerate(chunks):
            embedding = await self.client.embedding(text_chunk)
            self.vector_store.add(Chunk(relative_source, index, text_chunk), embedding)
        return len(chunks)

    async def index_directory(self, directory: str | Path) -> int:
        base = Path(directory).resolve()
        if not base.is_dir():
            raise FileNotFoundError(f"知识库目录不存在：{directory}")
        paths = sorted(path for path in base.rglob("*") if path.is_file() and path.suffix.lower() in {".md", ".txt"})
        total = 0
        for path in paths:
            total += await self.add_document(path, base_dir=base)
        return total

    async def ask(self, question: str) -> tuple[str, list[tuple[float, Chunk]]]:
        if not question.strip():
            raise ValueError("问题不能为空")
        # 查询阶段先把问题向量化，再从已建立的向量库取 Top-K 证据。
        query_vector = await self.client.embedding(question)
        matches = self.vector_store.search(query_vector, self.top_k)
        if not matches:
            return "知识库为空，没有可检索的文档。", []
        context = "\n\n".join(f"[来源: {chunk.source}，片段 {chunk.index + 1}]\n{chunk.text}" for _, chunk in matches)
        answer = await self.client.chat(
            "你是私有知识库问答助手。只能根据给定参考片段回答；证据不足时明确说知识库中没有找到答案，不要编造。回答尽量指出依据来源。",
            f"【参考片段】\n{context}\n\n【问题】\n{question}",
        )
        return answer.strip(), matches


async def main() -> None:
    kb_dir = Path(os.getenv("RAG_KB_DIR", "knowledge_base")).resolve()
    kb_dir.mkdir(parents=True, exist_ok=True)
    if not any(kb_dir.rglob("*.md")) and not any(kb_dir.rglob("*.txt")):
        (kb_dir / "agent_intro.txt").write_text(
            "ReAct Agent 通过 Thought、Action、Observation 循环边思考边行动。\n"
            "RAG 包含索引阶段和查询阶段：索引文档、分块、生成向量；查询时检索相关片段并交给模型回答。\n"
            "Plan & Solve 先规划任务，再按顺序执行子任务。", encoding="utf-8"
        )
    agent = RAGAgent()
    count = await agent.index_directory(kb_dir)
    print(f"已索引 {count} 个文本块。嵌入模型：{EMBED_MODEL}")
    while True:
        question = input("\n请输入知识库问题（exit 退出）：\n> ").strip()
        if question.lower() in {"exit", "quit", "退出"}:
            break
        try:
            answer, matches = await agent.ask(question)
        except Exception as exc:
            print(f"处理失败：{type(exc).__name__}: {exc}")
            continue
        print("\n检索证据：")
        for score, chunk in matches:
            print(f"- {chunk.source}#{chunk.index + 1} 相似度 {score:.3f}: {chunk.text[:120]}")
        print("\n==== 回答 ====\n" + answer)


if __name__ == "__main__":
    asyncio.run(main())
