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


def rebuild_chunks(db: Session, project_id: int) -> int:
    text = get_srs_text(db, project_id)
    if not text:
        return 0
    db.query(SRSChunk).filter(SRSChunk.project_id == project_id).delete()
    for i, chunk in enumerate(build_chunks(text)):
        db.add(SRSChunk(project_id=project_id, chunk_index=i, content=chunk))
    db.commit()
    return db.query(SRSChunk).filter(SRSChunk.project_id == project_id).count()
