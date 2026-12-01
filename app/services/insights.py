import json

from app.services.analyzer import pick_module_text
from app.services.llm import ask_llm

KEYS = ["actors", "technologies", "dependencies", "ambiguities", "missing_info"]


def extract_insights(text: str) -> dict:
    section = pick_module_text(text)
    prompt = (
        "You are a senior business analyst. Read this part of an SRS. Return ONLY "
        "valid JSON with these keys, each a list of short strings: "
        '"actors" (user roles and systems that interact with the product), '
        '"technologies" (technology stack and tools mentioned), '
        '"dependencies" (external services or systems the product depends on), '
        '"ambiguities" (unclear or contradictory statements in the SRS), '
        '"missing_info" (important details the SRS does not specify). '
        "Use only what is written in the text. Maximum 10 items per list. "
        "If a list has nothing, return an empty list.\n\n" + section
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        data = json.loads(raw)
        return {k: [str(x)[:300] for x in data.get(k, [])][:10] for k in KEYS}
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return {k: [] for k in KEYS}