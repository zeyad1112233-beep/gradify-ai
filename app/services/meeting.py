import json

from app.services.llm import ask_llm


def summarize_meeting(notes: str) -> dict:
    prompt = (
        "You are a project assistant. Read these meeting notes. Return ONLY valid "
        "JSON with three keys: \"summary\" (2 to 4 sentences), \"decisions\" (a list "
        "of decisions that were made) and \"action_items\" (a list of short strings "
        "like \"Owner: what to do, by when\" if the owner or date is mentioned). "
        "Use only what is written in the notes. If the notes are in Arabic, write "
        "the answer in simple Arabic and keep technical terms in English.\n\n"
        + notes[:15000]
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        data = json.loads(raw)
        return {
            "summary": str(data.get("summary", ""))[:1500],
            "decisions": [str(d) for d in data.get("decisions", [])][:20],
            "action_items": [str(a) for a in data.get("action_items", [])][:30],
        }
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return {"summary": notes[:300], "decisions": [], "action_items": []}