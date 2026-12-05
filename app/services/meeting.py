from app.services.llm import ask_llm_json


def _clean_items(raw):
    out = []
    for a in raw or []:
        if isinstance(a, dict):
            item = {
                "description": str(a.get("description") or a.get("task") or "").strip(),
                "assignee": str(a.get("assignee") or a.get("owner") or "").strip(),
                "deadline": str(a.get("deadline") or a.get("due") or "").strip(),
                "status": "Pending",
            }
        else:
            item = {"description": str(a).strip(), "assignee": "", "deadline": "", "status": "Pending"}
        if item["description"]:
            out.append(item)
    return out[:30]


def summarize_meeting(notes: str) -> dict:
    prompt = (
        "You are a project assistant. Read these meeting notes. Return ONLY valid JSON with four keys: "
        '"summary" (2 to 4 sentences), '
        '"key_points" (a list of the main discussion points, short strings), '
        '"decisions" (a list of decisions that were made), and '
        '"action_items" (a list of objects, each with "description", "assignee" and "deadline"; '
        'use an empty string when the owner or the date is not mentioned). '
        "Use only what is written in the notes. Never invent decisions or facts. "
        "If the notes are in Arabic, write the answer in simple Arabic and keep technical terms in English.\n\n"
        + notes[:15000]
    )
    try:
        data = ask_llm_json(prompt)
        return {
            "summary": str(data.get("summary", ""))[:1500],
            "key_points": [str(k) for k in data.get("key_points", [])][:20],
            "decisions": [str(d) for d in data.get("decisions", [])][:20],
            "action_items": _clean_items(data.get("action_items", [])),
        }
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return {"summary": notes[:300], "key_points": [], "decisions": [], "action_items": []}
