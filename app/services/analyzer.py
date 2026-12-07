import re
import time

from app.services.llm import ask_llm, ask_llm_json

# A short SRS goes to the model in one request. A long one is split at section
# boundaries so the whole document is read, not only its first pages.
SINGLE_CALL_CHARS = 60000
CHUNK_CHARS = 28000
MAX_CHUNKS = 16
MAX_REQUIREMENTS = 300

# A line only counts as a requirement when it states an obligation. This drops
# UI component lists and descriptive lines the model sometimes returns.
REQUIREMENT_RE = re.compile(
    r"\b(shall|must|should|required|requires|cannot|can not|may only|only|"
    r"never|prohibited|not allowed)\b",
    re.IGNORECASE,
)

HEADING_RE = re.compile(
    r"^\s*(?:"
    r"MODULE\s*\d+"
    r"|SECTION\s+\d+"
    r"|\d+(?:\.\d+)*\.?\s+[A-Z]"
    r"|[A-Z][A-Z0-9 &/()'\-]{6,}\s*$"
    r")"
)


def analyze_text(text: str) -> dict:
    flat = " ".join(line.strip() for line in text.splitlines() if line.strip())
    sentences = re.split(r"(?<=[.!?])\s+", flat)
    requirements = [
        s for s in sentences if re.search(r"\b(shall|must|should)\b", s, re.IGNORECASE)
    ]
    summary = " ".join(sentences[:3])[:500]
    return {"summary": summary, "requirements": requirements[:30]}


def select_document_text(text: str) -> str:
    """Return the document to analyse, trimmed only if it exceeds one request."""
    cleaned = text.strip()
    if len(cleaned) <= SINGLE_CALL_CHARS:
        return cleaned
    return cleaned[:SINGLE_CALL_CHARS]


def split_into_chunks(text: str) -> list[str]:
    """Cut the document at section headings, then pack the sections into chunks."""
    text = text.strip()
    if len(text) <= SINGLE_CALL_CHARS:
        return [text]

    sections, current = [], []
    for line in text.splitlines():
        if current and HEADING_RE.match(line):
            sections.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        sections.append("\n".join(current))

    chunks, buf = [], ""
    for section in sections:
        if len(section) > CHUNK_CHARS:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(section), CHUNK_CHARS):
                chunks.append(section[i:i + CHUNK_CHARS])
            continue
        if buf and len(buf) + len(section) + 1 > CHUNK_CHARS:
            chunks.append(buf)
            buf = section
        else:
            buf = (buf + "\n" + section) if buf else section
    if buf:
        chunks.append(buf)

    if len(chunks) > MAX_CHUNKS:
        step = len(chunks) / MAX_CHUNKS
        chunks = [chunks[int(i * step)] for i in range(MAX_CHUNKS)]

    return [c for c in chunks if c.strip()]


def requirement_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()[:160]


def pick_module_text(text: str, number: str = "05") -> str:
    n = int(number)
    starts = [
        m.start()
        for m in re.finditer(rf"MODULE\s*0?{n}\b", text, re.IGNORECASE)
        if m.start() > 3000
    ]
    if not starts:
        return text[:20000]
    start = starts[0]
    rest = text[start:]
    ends = []
    for pattern in (
        rf"MODULE\s*0?{n + 1}\b",
        r"Documentation\s*&\s*Diagram",
        r"Documentation\s*Home",
        r"Page\s*96\b",
    ):
        m = re.search(pattern, rest, re.IGNORECASE)
        if m and m.start() > 500:
            ends.append(m.start())
    end = min(ends) if ends else len(rest)
    return rest[:end][:40000]


def merge_summaries(summaries: list[str]) -> str:
    """Turn the per-section summaries into one summary of the whole document."""
    if not summaries:
        return ""
    if len(summaries) == 1:
        return summaries[0][:1000]

    joined = "\n".join("- " + s for s in summaries)
    prompt = (
        "You are a senior software requirements analyst. Below are short summaries "
        "of consecutive sections of ONE software requirements document. Write ONE "
        "summary of the whole document in 3 to 4 sentences of plain text. No lists, "
        "no headings, no bullet points.\n\n" + joined
    )
    try:
        return str(ask_llm(prompt)).strip()[:1000]
    except Exception as e:
        print("SUMMARY MERGE ERROR:", repr(e))
        return summaries[0][:1000]


def analyze_with_llm(text: str) -> dict:
    chunks = split_into_chunks(text)
    print("CHUNKS:", len(chunks))

    requirements: list[str] = []
    seen: set[str] = set()
    summaries: list[str] = []
    overviews: list[str] = []
    objectives: list[str] = []
    scopes: list[str] = []
    seen_obj: set[str] = set()
    seen_scope: set[str] = set()

    for index, section in enumerate(chunks, start=1):
        print("CHUNK %d/%d LENGTH: %d" % (index, len(chunks), len(section)))
        prompt = (
            "You are a senior software requirements analyst. Read this part of an SRS "
            "carefully. Extract EVERY individual requirement, do not summarize and do "
            "not merge similar ones. Cover all features in the text (for example "
            "Upload SRS, Project Analyzer, Generated Modules, Generated Tasks, "
            "Roadmap, Chat Assistant, Meeting Summary, Recommendations). "
            "Return ONLY valid JSON with six keys: "
            '"overview" (1 to 2 sentences: what this part of the system is), '
            '"objectives" (a list of 3 to 6 short strings: what it must achieve), '
            '"scope" (a list of 3 to 6 short strings: what is inside this module '
            "and what is explicitly outside it), "
            "summary: 3 to 4 sentences about the whole module. overview: 1 to 2 sentences saying what this part of the system is. objectives: a list of 3 to 6 short strings. scope: a list of 3 to 6 short strings, what is inside this module and what is outside it. "
            '"functional" (a list of strings: what the system must DO) and '
            '"non_functional" (a list of strings: quality attributes such as '
            "performance, security, usability, reliability or capacity, keeping "
            "any number the text gives). "
            "Write each functional requirement as one complete sentence that "
            'starts with the feature name, like "Roadmap: The system shall ...". '
            "Write each non-functional requirement as one complete sentence that "
            'starts with its category, like "Performance: The system shall answer '
            'within 3 seconds.". Include business rules, validations, constraints, '
            "statuses and outputs. Use only what is written in the text, do not "
            "invent anything.\n\n" + section
        )
        try:
            data = ask_llm_json(prompt)
        except Exception as e:
            print("LLM ERROR on chunk", index, repr(e))
            continue

        part = str(data.get("summary", "")).strip()
        if part:
            summaries.append(part[:1000])

        ov = str(data.get("overview", "")).strip()
        if ov and not overviews:
            overviews.append(ov[:600])
        for item in data.get("objectives", []) or []:
            value = str(item).strip()
            if len(value) >= 8:
                k = requirement_key(value)
                if k not in seen_obj:
                    seen_obj.add(k)
                    objectives.append(value[:300])
        for item in data.get("scope", []) or []:
            value = str(item).strip()
            if len(value) >= 8:
                k = requirement_key(value)
                if k not in seen_scope:
                    seen_scope.add(k)
                    scopes.append(value[:300])

        functional = data.get("functional")
        if not isinstance(functional, list):
            functional = data.get("requirements", [])
        non_functional = data.get("non_functional")
        if not isinstance(non_functional, list):
            non_functional = []

        pairs_in = [("[FR] ", str(r)) for r in functional]
        pairs_in += [("[NFR] ", str(r)) for r in non_functional]

        for tag, item in pairs_in:
            value = item.strip()
            if not value or len(value) < 25:
                continue
            if tag == "[FR] " and not REQUIREMENT_RE.search(value):
                continue
            key = requirement_key(value)
            if key in seen:
                continue
            seen.add(key)
            requirements.append(tag + value)

        if index < len(chunks):
            time.sleep(1)

    if not requirements:
        print("LLM failed on every chunk, using the regex pass instead")
        return analyze_text(text)

    print("REQUIREMENTS:", len(requirements), "OBJ:", len(objectives), "SCOPE:", len(scopes))
    return {
        "summary": merge_summaries(summaries),
        "overview": overviews[0] if overviews else "",
        "objectives": objectives[:10],
        "scope": scopes[:10],
        "requirements": requirements[:MAX_REQUIREMENTS],
    }
