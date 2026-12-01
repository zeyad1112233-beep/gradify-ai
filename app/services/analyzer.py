import json
import re

from app.services.llm import ask_llm


def analyze_text(text: str) -> dict:
    flat = " ".join(line.strip() for line in text.splitlines() if line.strip())
    sentences = re.split(r"(?<=[.!?])\s+", flat)
    requirements = [
        s for s in sentences if re.search(r"\b(shall|must|should)\b", s, re.IGNORECASE)
    ]
    summary = " ".join(sentences[:3])[:500]
    return {"summary": summary, "requirements": requirements[:30]}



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

def analyze_with_llm(text: str) -> dict:
    section = pick_module_text(text)
    print("SECTION LENGTH:", len(section))
    prompt = (
        "You are a senior software requirements analyst. Read this part of an SRS "
        "carefully. Extract EVERY individual requirement, do not summarize and do "
        "not merge similar ones. Cover all features in the text (for example "
        "Upload SRS, Project Analyzer, Generated Modules, Generated Tasks, "
        "Roadmap, Chat Assistant, Meeting Summary, Recommendations). "
        "Return ONLY valid JSON with two keys: "
        '"summary" (3 to 4 sentences about the whole module) and '
        '"requirements" (a list of strings). Write each requirement as one '
        'complete sentence that starts with the feature name, like '
        '"Roadmap: The system shall ...". Include business rules, validations, '
        "constraints, statuses and outputs. Use only what is written in the "
        "text, do not invent anything.\n\n" + section
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        data = json.loads(raw)
        reqs = [str(r) for r in data.get("requirements", [])][:80]
        print("REQUIREMENTS:", len(reqs))
        return {
            "summary": str(data.get("summary", ""))[:1000],
            "requirements": reqs,
        }
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return analyze_text(text)