"""Traditional Vector RAG service: chunking, embeddings, and pgvector / cosine search."""

import json
import math
from typing import Sequence
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app import database as db_module
from app.models import DocumentChunk
from app.services.ai_service import AIServiceError

CHUNK_SIZE = 1200     # Target characters per chunk
CHUNK_OVERLAP = 200   # Overlapping characters to preserve boundary context
EMBED_BATCH_SIZE = 32 # Number of chunks embedded per API call


def chunk_text(
    text_val: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[str]:
    """Split document text into overlapping chunks, preferring line boundaries."""
    cleaned = text_val.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)

    while start < length:
        end = min(start + chunk_size, length)
        if end < length:
            newline_pos = cleaned.rfind("\n", start + chunk_size // 2, end)
            if newline_pos != -1:
                end = newline_pos + 1
            else:
                space_pos = cleaned.rfind(" ", start + chunk_size // 2, end)
                if space_pos != -1:
                    end = space_pos + 1

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= length:
            break
        start = max(end - overlap, start + 1)

    return chunks


def embed_texts(settings: Settings, texts: Sequence[str]) -> list[list[float]]:
    """Generate vector embeddings for a list of strings using Gemini or OpenAI."""
    if not texts:
        return []
    if not settings.is_ai_configured:
        raise AIServiceError(
            "AI API key is not configured. Please set GEMINI_API_KEY or OPENAI_API_KEY in backend/.env.",
            status_code=503,
        )

    provider = settings.ai_provider.strip().lower()
    vectors: list[list[float]] = []

    try:
        if provider == "openai":
            from openai import OpenAI

            client = OpenAI(api_key=settings.openai_api_key)
            for i in range(0, len(texts), EMBED_BATCH_SIZE):
                batch = list(texts[i : i + EMBED_BATCH_SIZE])
                res = client.embeddings.create(
                    model=settings.openai_embedding_model,
                    input=batch,
                )
                vectors.extend([item.embedding for item in res.data])
            return vectors

        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = list(texts[i : i + EMBED_BATCH_SIZE])
            res = client.models.embed_content(
                model=settings.gemini_embedding_model,
                contents=batch,
            )
            vectors.extend([list(emb.values) for emb in res.embeddings])
        return vectors
    except AIServiceError:
        raise
    except Exception as exc:
        raise AIServiceError(
            f"Failed to generate embeddings from {provider}: {exc}"
        ) from exc


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length embedding vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _format_pgvector(vec: Sequence[float]) -> str:
    # Format Python float list as pgvector literal string "[0.1,0.2,...]"
    return "[" + ",".join(f"{v:.8f}" for v in vec) + "]"


def index_document_chunks(
    db: Session, settings: Settings, document_id: int, doc_text: str
) -> int:
    """Chunk a document, compute embeddings, and store them in PostgreSQL (and pgvector if enabled)."""
    chunks = chunk_text(doc_text)
    if not chunks:
        return 0

    vectors = embed_texts(settings, chunks)
    inserted: list[tuple[DocumentChunk, list[float]]] = []
    for idx, (chunk_str, vec) in enumerate(zip(chunks, vectors)):
        row = DocumentChunk(
            document_id=document_id,
            chunk_index=idx,
            content=chunk_str,
            embedding_json=json.dumps(vec),
        )
        db.add(row)
        inserted.append((row, vec))
    db.flush()

    # Populate native pgvector column when extension is active on PostgreSQL
    if db_module.PGVECTOR_ENABLED and db.bind and db.bind.dialect.name == "postgresql":
        for row, vec in inserted:
            db.execute(
                text(
                    "UPDATE document_chunks SET embedding = CAST(:vec AS vector) WHERE id = :id"
                ),
                {"vec": _format_pgvector(vec), "id": row.id},
            )

    return len(chunks)


def retrieve_relevant_chunks(
    db: Session,
    settings: Settings,
    document_id: int,
    document_text: str,
    question: str,
    top_k: int | None = None,
) -> list[tuple[int, str, float]]:
    """Retrieve Top-K relevant chunks using native pgvector SQL (<=>) or Python cosine fallback."""
    k = top_k or settings.rag_top_k
    stored_chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()

    if not stored_chunks:
        index_document_chunks(db, settings, document_id, document_text)
        db.commit()
        stored_chunks = db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index.asc())
        ).all()

    if not stored_chunks:
        return []

    query_vec = embed_texts(settings, [question])[0]

    # Native pgvector cosine distance query when available on PostgreSQL
    if db_module.PGVECTOR_ENABLED and db.bind and db.bind.dialect.name == "postgresql":
        rows = db.execute(
            text(
                "SELECT chunk_index, content, 1 - (embedding <=> CAST(:qvec AS vector)) AS score "
                "FROM document_chunks "
                "WHERE document_id = :doc_id AND embedding IS NOT NULL "
                "ORDER BY embedding <=> CAST(:qvec AS vector) "
                "LIMIT :k"
            ),
            {"qvec": _format_pgvector(query_vec), "doc_id": document_id, "k": k},
        ).fetchall()
        if rows:
            top = [(int(r[0]), str(r[1]), float(r[2])) for r in rows]
            return sorted(top, key=lambda x: x[0])

    # Portable Python cosine similarity fallback (used on SQLite tests or PG without pgvector DLL)
    scored: list[tuple[int, str, float]] = []
    for ch in stored_chunks:
        vec = json.loads(ch.embedding_json)
        score = cosine_similarity(query_vec, vec)
        scored.append((ch.chunk_index, ch.content, score))

    top_chunks = sorted(scored, key=lambda x: x[2], reverse=True)[:k]
    return sorted(top_chunks, key=lambda x: x[0])
