import json
import re

from sqlalchemy.orm import Session

from app.models import SRSChunk, SRSDocument


STOP = {
    "the", "and", "for", "with", "that", "this", "from", "shall", "system",
    "are", "was", "were", "has", "have", "will", "can", "into", "each",
    "في", "من", "على", "عن", "اللي", "ايه", "إيه", "هو", "هي", "ده", "دي",
    "ازاي", "إزاي", "كام", "هل", "ولا",
}


def build_chunks(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + size].strip())
        start += size - overlap
    return [c for c in chunks if len(c) > 100]


def tokens(text: str) -> list[str]:
    words = re.findall(r"[\w\u0600-\u06FF]+", text.lower())
    return [w for w in words if len(w) > 2 and w not in STOP]


def retrieve(db: Session, project_id: int, question: str, k: int = 5) -> list[dict]:
    chunks = db.query(SRSChunk).filter(SRSChunk.project_id == project_id).all()
    if not chunks:
        return []
    vector_hits = _vector_retrieve(chunks, question, k)
    if vector_hits:
        return vector_hits
    q = set(tokens(question))
    if not q:
        return []
    scored = []
    for c in chunks:
        words = tokens(c.content)
        if not words:
            continue
        hit = sum(1 for w in words if w in q)
        if hit:
            scored.append((hit / (len(words) ** 0.5), c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"id": c.id, "chunk_index": c.chunk_index, "content": c.content}
        for _, c in scored[:k]
    ]


# ---------------------------------------------------------------------------
# BACKEND - not part of the AI discussion
# (database access only - the retrieval maths is above)
# ---------------------------------------------------------------------------


def get_srs_text(db: Session, project_id: int) -> str:
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == project_id)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    if not doc:
        return ""
    for name in ("text", "content", "extracted_text", "srs_text", "raw_text"):
        value = getattr(doc, name, None)
        if value:
            return str(value)
    return ""


def _vector_retrieve(chunks, question: str, k: int) -> list[dict]:
    # Rank stored chunk vectors against the question (SRS 6-FR-02).
    from app.services.embeddings import cosine, embed_texts

    with_vector = [c for c in chunks if getattr(c, "vector", None)]
    if not with_vector:
        return []
    try:
        qv = embed_texts([question])[0]
    except Exception as e:
        print("EMBEDDING THE QUESTION FAILED, using keywords:", repr(e))
        return []
    scored = []
    for c in with_vector:
        try:
            vec = json.loads(c.vector)
        except Exception:
            continue
        score = cosine(qv, vec)
        if score > 0.15:
            scored.append((score, c))
    if not scored:
        return []
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"id": c.id, "chunk_index": c.chunk_index, "content": c.content, "score": round(s, 3)}
        for s, c in scored[:k]
    ]


def rebuild_chunks(db: Session, project_id: int) -> int:
    text = get_srs_text(db, project_id)
    if not text:
        return 0
    db.query(SRSChunk).filter(SRSChunk.project_id == project_id).delete()
    rows = []
    for i, chunk in enumerate(build_chunks(text)):
        row = SRSChunk(project_id=project_id, chunk_index=i, content=chunk)
        db.add(row)
        rows.append(row)
    db.commit()
    if rows:
        try:
            from app.services.embeddings import embed_texts

            vectors = embed_texts([r.content for r in rows])
            for row, vec in zip(rows, vectors):
                row.vector = json.dumps(vec)
            db.commit()
            print("EMBEDDINGS STORED:", len(vectors))
        except Exception as e:
            print("EMBEDDINGS FAILED, keyword search stays:", repr(e))
    return db.query(SRSChunk).filter(SRSChunk.project_id == project_id).count()
