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
    parts = re.split(r"(?=MODULE\s*0?\d)", text, flags=re.IGNORECASE)
    wanted = [
        p for p in parts
        if re.match(rf"\s*MODULE\s*0?{int(number)}\b", p, re.IGNORECASE)
        and len(p) > 300
    ]
    if wanted:
        return "\n".join(wanted)[:30000]
    return text[:20000]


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