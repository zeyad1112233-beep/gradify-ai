"""Text embeddings for SRS chunk retrieval (SRS 6-FR-02).

Chunks are stored as vectors and a question is compared to them with cosine
similarity. If the embedding model is unavailable the callers fall back to the
keyword search, so chat keeps working either way.
"""
import os

from google import genai

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

# gemini-embedding-001 is what this key can use (text-embedding-004 is 404 on v1).
MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
BATCH = 16

_client = None


def _get_client():
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set in .env")
        _client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )
    return _client


def embed_texts(texts):
    client = _get_client()
    out = []
    for i in range(0, len(texts), BATCH):
        batch = [t if t.strip() else " " for t in texts[i:i + BATCH]]
        response = client.models.embed_content(model=MODEL, contents=batch)
        for item in response.embeddings:
            out.append(list(item.values))
    return out


def cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if not na or not nb:
        return 0.0
    return dot / (na * nb)
