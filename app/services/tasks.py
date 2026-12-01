import json

from app.services.llm import ask_llm


def generate_tasks(modules: list[dict]) -> list[dict]:
    listing = "\n".join(
        f"{m['id']}: {m['name']} - {m['description']}" for m in modules
    )
    prompt = (
        "You are a software project planner. For each module below, create 3 to 5 "
        "development tasks. Return ONLY a valid JSON list. Each item has: "
        '"module_id" (integer from the list), "title" (short), "description" '
        '(one sentence), "estimate_hours" (integer), and "depends_on" (a list of '
        "titles of other tasks it needs first, or an empty list). "
        "Use only what the modules describe.\n\n" + listing
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("["): raw.rfind("]") + 1]
        valid_ids = {m["id"] for m in modules}
        tasks = []
        for i in json.loads(raw):
            if int(i["module_id"]) not in valid_ids:
                continue
            tasks.append(
                {
                    "module_id": int(i["module_id"]),
                    "title": str(i["title"])[:150],
                    "description": str(i.get("description", "")),
                    "estimate_hours": int(i.get("estimate_hours", 0)),
                    "depends_on": [str(d) for d in i.get("depends_on", [])],
                }
            )
        return tasks[:40]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return []