"""
JARVIS — Episodic Memory (ChromaDB + nomic-embed-text)
Stores every conversation turn as a vector embedding.
Retrieves semantically relevant memories before each LLM call.
"""
from __future__ import annotations

import time
import json
from pathlib import Path
from loguru import logger


class EpisodicMemory:
    """
    Long-term memory for JARVIS using ChromaDB.

    - Embeddings via nomic-embed-text (Ollama)
    - Persistence at data/chroma/
    - Retrieves top-K relevant memories per query
    """

    def __init__(self, config: dict):
        self.enabled      = config.get("enabled", True)
        self.chroma_path  = config.get("chroma_path", "data/chroma")
        self.embed_model  = config.get("embed_model", "nomic-embed-text")
        self.ollama_url   = config.get("ollama_url", "http://localhost:11434")
        self.top_k        = config.get("top_k", 4)
        self._collection  = None
        self._ready       = False

        if self.enabled:
            self._init_db()

    def _init_db(self) -> None:
        try:
            import chromadb
            from chromadb.config import Settings

            client = chromadb.PersistentClient(
                path=self.chroma_path,
                settings=Settings(anonymized_telemetry=False),
            )
            self._collection = client.get_or_create_collection(
                name="jarvis_episodic",
                metadata={"hnsw:space": "cosine"},
            )
            self._ready = True
            count = self._collection.count()
            logger.info(f"Episodic memory ready — {count} memories stored")
        except ImportError:
            logger.warning("chromadb not installed — memory disabled. Run: pip install chromadb")
        except Exception as e:
            logger.error(f"Memory init failed: {e}")

    def _embed(self, text: str) -> list[float] | None:
        """Get embedding from Ollama nomic-embed-text."""
        try:
            import urllib.request, json as _json
            payload = _json.dumps({"model": self.embed_model, "prompt": text}).encode()
            req = urllib.request.Request(
                f"{self.ollama_url}/api/embeddings",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = _json.loads(resp.read())
                return data.get("embedding")
        except Exception as e:
            logger.debug(f"Embedding failed: {e}")
            return None

    def store(self, user_msg: str, assistant_msg: str) -> None:
        """Store a conversation turn in memory."""
        if not self._ready:
            return
        try:
            text = f"User: {user_msg}\nJARVIS: {assistant_msg}"
            embedding = self._embed(text)
            if not embedding:
                return

            doc_id = f"mem_{int(time.time() * 1000)}"
            self._collection.add(
                ids=[doc_id],
                documents=[text],
                embeddings=[embedding],
                metadatas=[{
                    "timestamp": time.time(),
                    "user": user_msg[:200],
                    "assistant": assistant_msg[:200],
                }],
            )
        except Exception as e:
            logger.debug(f"Memory store failed: {e}")

    def search(self, query: str, top_k: int | None = None) -> str:
        """
        Retrieve top-K relevant memories for a query.
        Returns a formatted string to inject into context, or empty string.
        """
        if not self._ready or self._collection.count() == 0:
            return ""

        k = top_k or self.top_k
        try:
            embedding = self._embed(query)
            if not embedding:
                return ""

            results = self._collection.query(
                query_embeddings=[embedding],
                n_results=min(k, self._collection.count()),
                include=["documents", "metadatas", "distances"],
            )

            docs = results.get("documents", [[]])[0]
            dists = results.get("distances", [[]])[0]

            if not docs:
                return ""

            # Filter by relevance (cosine distance < 0.5 = relevant)
            relevant = [
                (doc, dist) for doc, dist in zip(docs, dists)
                if dist < 0.5
            ]
            if not relevant:
                return ""

            lines = ["[RELEVANT MEMORIES from past conversations:]"]
            for doc, dist in relevant:
                lines.append(f"  • {doc[:300]}")
            lines.append("")
            return "\n".join(lines)

        except Exception as e:
            logger.debug(f"Memory search failed: {e}")
            return ""

    def clear(self) -> None:
        """Wipe all memories."""
        if self._ready and self._collection:
            try:
                self._collection.delete(where={"timestamp": {"$gt": 0}})
                logger.info("Episodic memory cleared.")
            except Exception as e:
                logger.error(f"Memory clear failed: {e}")

    @property
    def count(self) -> int:
        if self._ready and self._collection:
            return self._collection.count()
        return 0
