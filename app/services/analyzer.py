import re


def analyze_text(text: str) -> dict:
    flat = " ".join(line.strip() for line in text.splitlines() if line.strip())
    sentences = re.split(r"(?<=[.!?])\s+", flat)
    requirements = [
        s for s in sentences if re.search(r"\b(shall|must|should)\b", s, re.IGNORECASE)
    ]
    summary = " ".join(sentences[:3])[:500]
    return {"summary": summary, "requirements": requirements[:30]}