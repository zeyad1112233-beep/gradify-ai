import json

from app.services.llm import ask_llm


def generate_modules(requirements: list[str]) -> list[dict]:
    prompt = (
        "You are a software architect. Group these requirements into 3 to 6 "
        "logical project modules. Return ONLY a valid JSON list. Each item has "
        '"name" (short) and "description" (one sentence). '
        "Use only what is in the requirements.\n\n"
        + "\n".join("- " + r for r in requirements)
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("["): raw.rfind("]") + 1]
        items = json.loads(raw)
        return [
            {"name": str(i["name"])[:100], "description": str(i.get("description", ""))}
            for i in items
        ][:8]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return [{"name": "AI Workspace", "description": "All requirements (fallback)."}]