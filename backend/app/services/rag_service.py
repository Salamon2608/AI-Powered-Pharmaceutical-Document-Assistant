"""Traditional Vector RAG service: chunking, embeddings, and pgvector / cosine search."""

import json  # Serializes 3072-dim float vectors into JSON strings for fallback storage
import math  # Provides sqrt() for vector norm calculation in cosine similarity
from typing import Sequence
from sqlalchemy import select, text  # ORM SELECT builder & raw SQL runner for pgvector
from sqlalchemy.orm import Session

from app.config import Settings
from app import database as db_module  # Holds runtime PGVECTOR_ENABLED flag
from app.models import DocumentChunk
from app.services.ai_service import AIServiceError

CHUNK_SIZE = 1200      # Target maximum characters per text chunk
CHUNK_OVERLAP = 200    # Overlap between consecutive chunks to preserve context
EMBED_BATCH_SIZE = 32  # Max chunks sent per embedding API request

#chunk text
def chunk_text(
    text_val: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[str]:
    """Split document text into overlapping chunks, preferring line boundaries."""
    cleaned = text_val.strip()  # Remove leading/trailing whitespace
    if not cleaned:
        return []  # Nothing to chunk if text is empty
    if len(cleaned) <= chunk_size:
        return [cleaned]  # Short documents fit in a single chunk

    chunks: list[str] = []
    start = 0
    length = len(cleaned)

    while start < length:
        end = min(start + chunk_size, length)  # Tentative slice end
        if end < length:
            # Prefer breaking at a newline so table rows stay intact
            newline_pos = cleaned.rfind("\n", start + chunk_size // 2, end)
            if newline_pos != -1:
                end = newline_pos + 1
            else:
                # Fall back to breaking on a space so words aren't cut in half
                space_pos = cleaned.rfind(" ", start + chunk_size // 2, end)
                if space_pos != -1:
                    end = space_pos + 1

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)  # Save non-empty chunk

        if end >= length:
            break  # Reached the end of the document
        start = max(end - overlap, start + 1)  # Step back by overlap chars for next chunk

    return chunks

#embed texts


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
                batch = list(texts[i : i + EMBED_BATCH_SIZE])  # Slice batch of 32 texts
                res = client.embeddings.create(
                    model=settings.openai_embedding_model,
                    input=batch,
                )
                vectors.extend([item.embedding for item in res.data])
            return vectors

        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = list(texts[i : i + EMBED_BATCH_SIZE])  # Slice batch of 32 texts
            res = client.models.embed_content(
                model=settings.gemini_embedding_model,  # e.g. gemini-embedding-2 (3072-dim)
                contents=batch,
            )
            vectors.extend([list(emb.values) for emb in res.embeddings])  # Extract float lists
        return vectors
    except AIServiceError:
        raise
    except Exception as exc:
        raise AIServiceError(
            f"Failed to generate embeddings from {provider}: {exc}"
        ) from exc

#cosine similarity
def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length embedding vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0  # Guard against empty or mismatched vectors
    dot = sum(a * b for a, b in zip(vec_a, vec_b))  # Dot product A · B
    norm_a = math.sqrt(sum(a * a for a in vec_a))   # Magnitude ||A||
    norm_b = math.sqrt(sum(b * b for b in vec_b))   # Magnitude ||B||
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0  # Avoid division by zero
    return dot / (norm_a * norm_b)  # Score in [-1.0, 1.0]; closer to 1.0 = more similar

#format vector for pgvector
def _format_pgvector(vec: Sequence[float]) -> str:
    # Format Python float list into pgvector SQL literal "[0.12345678,...]"
    return "[" + ",".join(f"{v:.8f}" for v in vec) + "]"

#index document chunks
def index_document_chunks(
    db: Session, settings: Settings, document_id: int, doc_text: str
) -> int:
    """Chunk a document, compute embeddings, and store them in PostgreSQL (and pgvector if enabled)."""
    chunks = chunk_text(doc_text)  # Split text into overlapping chunks
    if not chunks:
        return 0

    vectors = embed_texts(settings, chunks)  # Generate 3072-dim vector per chunk
    inserted: list[tuple[DocumentChunk, list[float]]] = []
    for idx, (chunk_str, vec) in enumerate(zip(chunks, vectors)):
        row = DocumentChunk(
            document_id=document_id,
            chunk_index=idx,
            content=chunk_str,
            embedding_json=json.dumps(vec),  # Store JSON copy for portable fallback
        )
        db.add(row)
        inserted.append((row, vec))
    db.flush()  # Populate auto-generated row.id values before pgvector UPDATE

    # Populate native pgvector column when the extension is active on PostgreSQL
    if db_module.PGVECTOR_ENABLED and db.bind and db.bind.dialect.name == "postgresql":
        for row, vec in inserted:
            db.execute(
                text(
                    "UPDATE document_chunks SET embedding = CAST(:vec AS vector) WHERE id = :id"
                ),
                {"vec": _format_pgvector(vec), "id": row.id},
            )

    return len(chunks)

#retrieve relevant chunks
def retrieve_relevant_chunks(
    db: Session,
    settings: Settings,
    document_id: int,
    document_text: str,
    question: str,
    top_k: int | None = None,
) -> list[tuple[int, str, float]]:
    """Retrieve Top-K relevant chunks using native pgvector SQL (<=>) or Python cosine fallback."""
    k = top_k or settings.rag_top_k  # Default Top-5 chunks
    stored_chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()

    # Lazily chunk & embed older documents that were uploaded before Vector RAG was added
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

    query_vec = embed_texts(settings, [question])[0]  # Embed user question into 3072-dim vector

    # Fast native pgvector SQL cosine distance (<=>) when extension is active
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
            return sorted(top, key=lambda x: x[0])  # Re-order by chunk_index for natural reading

    # Portable Python cosine similarity fallback (SQLite tests or PG without pgvector DLL)
    scored: list[tuple[int, str, float]] = []
    for ch in stored_chunks:
        vec = json.loads(ch.embedding_json)  # Parse stored JSON float vector
        score = cosine_similarity(query_vec, vec)  # Compute similarity score
        scored.append((ch.chunk_index, ch.content, score))

    # Pick Top-K highest-scoring chunks, then sort back into document reading order
    top_chunks = sorted(scored, key=lambda x: x[2], reverse=True)[:k]
    return sorted(top_chunks, key=lambda x: x[0])
