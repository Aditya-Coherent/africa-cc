"""Embedding generation — OpenAI text-embedding-3-small."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from openai import OpenAI

from backend.enrichment.common import log, get_connection

MODEL = "text-embedding-3-small"
BATCH_SIZE = 100
MAX_CHARS = 24_000


def load_articles(db_path: str, lookback_hours: int = 0) -> list[dict]:
    conn = get_connection(db_path)
    if lookback_hours > 0:
        from datetime import datetime, timezone, timedelta
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=lookback_hours)).isoformat()
        rows = conn.execute(
            "SELECT id, title, summary, content, fingerprint FROM articles WHERE published_at >= %s ORDER BY geo_score DESC, id",
            (cutoff,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, title, summary, content, fingerprint FROM articles ORDER BY geo_score DESC, id"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def build_text(article: dict) -> str:
    parts = []
    if article.get("title"):
        parts.append(article["title"].strip())
    if article.get("summary"):
        parts.append(article["summary"].strip())
    if article.get("content"):
        parts.append(article["content"].strip())
    return "\n\n".join(parts)[:MAX_CHARS]


def embed_batch(client: OpenAI, texts: list[str]) -> list[list[float]]:
    response = client.embeddings.create(model=MODEL, input=texts)
    return [item.embedding for item in response.data]


# ---------------------------------------------------------------------------
# Pipeline step
# ---------------------------------------------------------------------------

class EmbedderStep:
    name = "generating_embeddings"
    progress_start = 25
    progress_end = 40

    def run(self, context: dict, on_progress: Optional[Callable[[str], None]] = None) -> dict:
        db_path: str = context["db_path"]
        out = Path(context["run_dir"])
        out.mkdir(parents=True, exist_ok=True)

        if mock := context.get("_mock"):
            meta = mock.load("embeddings")
            total = meta.get("total_articles", 20)
            dims = meta.get("embedding_dims", 1536)
            np.save(str(out / "embeddings.npy"), np.zeros((total, dims), dtype=np.float32))

            all_ids = [r[0] for r in get_connection(db_path).execute("SELECT id FROM articles").fetchall()]
            with open(str(out / "embeddings_ids.json"), "w") as f:
                json.dump(all_ids, f)

            log(on_progress, f"[MOCK] Dummy embeddings: ({total}, {dims})")
            return {**context, "embeddings_path": str(out / "embeddings.npy"),
                    "embedding_dims": dims, "_step_summary": f"[MOCK] Dummy embeddings ({total}, {dims})"}

        from backend.config import get_settings
        settings = get_settings()

        if not settings.openai_api_key:
            log(on_progress, "ERROR: OPENAI_API_KEY not set")
            return {**context, "embeddings_path": "", "embedding_dims": 0, "_step_summary": "No API key"}

        client = OpenAI(api_key=settings.openai_api_key)
        articles = load_articles(db_path, lookback_hours=context.get("hours", 120))
        total = len(articles)

        # Check shared embedding cache using content fingerprints (stable across runs)
        emb_path = out / "embeddings.npy"
        ids_path = out / "embeddings_ids.json"
        shared_dir = out.parent  # data_dir
        shared_emb = shared_dir / "shared_embeddings.npy"
        shared_fps_path = shared_dir / "shared_embeddings_fps.json"
        current_fps = sorted(a["fingerprint"] for a in articles if a.get("fingerprint"))

        if shared_emb.exists() and shared_fps_path.exists():
            with open(shared_fps_path) as f:
                cached_fps = json.load(f)
            if cached_fps == current_fps:
                import shutil
                shutil.copy2(str(shared_emb), str(emb_path))
                with open(str(ids_path), "w") as f:
                    json.dump([a["id"] for a in articles], f)
                matrix = np.load(str(emb_path))
                dims = matrix.shape[1] if matrix.ndim == 2 else 0
                log(on_progress, f"Embeddings cached — {total} articles ({dims}d)")
                return {**context, "embeddings_path": str(emb_path),
                        "embedding_dims": dims, "_step_summary": f"Cached embeddings ({total}, {dims}d)"}

        log(on_progress, f"Embedding {total} articles...")

        all_ids: list[int] = []
        all_embeddings: list[list[float]] = []
        for start in range(0, total, BATCH_SIZE):
            batch = articles[start:start + BATCH_SIZE]
            embeddings = embed_batch(client, [build_text(a) for a in batch])
            all_embeddings.extend(embeddings)
            all_ids.extend(a["id"] for a in batch)
            log(on_progress, f"Embedded {min(start + BATCH_SIZE, total)}/{total}")
            if start + BATCH_SIZE < total:
                time.sleep(0.05)

        matrix = np.array(all_embeddings, dtype=np.float32)
        np.save(str(emb_path), matrix)
        with open(str(ids_path), "w") as f:
            json.dump(all_ids, f)

        # Save to shared cache for reuse across runs (fingerprint-keyed)
        import shutil
        shutil.copy2(str(emb_path), str(shared_emb))
        with open(str(shared_fps_path), "w") as f:
            json.dump(current_fps, f)

        dims = matrix.shape[1] if matrix.ndim == 2 else 0
        log(on_progress, f"Saved embeddings: {matrix.shape}")
        return {**context, "embeddings_path": str(emb_path),
                "embedding_dims": dims, "_step_summary": f"Embedded {total} articles ({dims}d)"}
