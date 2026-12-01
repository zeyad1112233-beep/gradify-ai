from app.services.llm import ask_llm_json

PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}


def generate_tasks(modules: list[dict]) -> list[dict]:
    lines = []
    for m in modules:
        line = f"Module {m['id']}: {m['name']} (priority {m.get('priority')}) - {m['description']}"
        reqs = m.get("requirements") or []
        if reqs:
            line += "\n  Requirements: " + " | ".join(str(r)[:150] for r in reqs[:8])
        lines.append(line)
    listing = "\n".join(lines)

    prompt = (
        "You are a senior software project planner for a student team building a "
        "web app with a FastAPI backend and a frontend. For EACH module below, "
        "create 3 to 6 concrete development tasks.\n"
        "Rules:\n"
        "- Every module must get at least 3 tasks. Never skip a module.\n"
        "- Each task is one deliverable a developer can finish and test, "
        "for example: 'Build POST /upload endpoint', 'Design chunking logic'. "
        "Start titles with a verb. No vague tasks like 'Testing' or 'Documentation'.\n"
        "- Task titles must be unique across ALL modules (add the module topic if needed).\n"
        "- description is one sentence: what is built and how it is checked.\n"
        "- estimate_hours is an integer from 4 to 24 (a task above 24 hours must be split).\n"
        "- priority: High only for tasks other tasks depend on, otherwise Medium or Low.\n"
        "- depends_on lists EXACT titles of tasks that must finish first. Mostly inside "
        "the same module, and across modules only when it is a real need "
        "(e.g. chat needs the chunks task). A task must never depend on itself "
        "and there must be no cycles.\n"
        "- Use only what the modules describe. Do not invent features or outside tools.\n"
        'Return ONLY a valid JSON list. Each item has: "module_id" (integer), "title", '
        '"description", "estimate_hours", "priority", "depends_on".\n\n' + listing
    )
    try:
        valid_ids = {m["id"] for m in modules}
        tasks = []
        seen = set()
        for i in ask_llm_json(prompt):
            if int(i["module_id"]) not in valid_ids:
                continue
            title = str(i["title"]).strip()[:150]
            if not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            hours = int(i.get("estimate_hours", 8) or 8)
            tasks.append(
                {
                    "module_id": int(i["module_id"]),
                    "title": title,
                    "description": str(i.get("description", "")),
                    "estimate_hours": max(4, min(hours, 40)),
                    "priority": PRIORITIES.get(str(i.get("priority", "")).lower(), "Medium"),
                    "depends_on": [str(d).strip() for d in i.get("depends_on", [])],
                }
            )
        titles = {t["title"] for t in tasks}
        for t in tasks:
            t["depends_on"] = [d for d in t["depends_on"] if d in titles and d != t["title"]]
        return tasks[:80]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return []
