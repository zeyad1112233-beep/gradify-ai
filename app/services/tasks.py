"""Task generation.

v2 changes vs v1:
- no hardcoded "web app with FastAPI backend and frontend". The stack now comes
  from the project's own SRS (optional `stack` argument). Without it the model
  must infer the stack from the modules.
- explicit rule: if the system has no server, do not create API / endpoint /
  database tasks. This is what forced a backend onto an offline-only app.
- explicit rule: do not add features the module does not describe.
- optional `roles`: when given, every task gets a role_key from that list.
"""

from app.services.llm import ask_llm_json

PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}


def generate_tasks(modules: list[dict], stack: str = "", roles: list[dict] | None = None) -> list[dict]:
    lines = []
    for m in modules:
        line = f"Module {m['id']}: {m['name']} (priority {m.get('priority')}) - {m['description']}"
        reqs = m.get("requirements") or []
        if reqs:
            line += "\n  Requirements: " + " | ".join(str(r)[:150] for r in reqs[:8])
        lines.append(line)
    listing = "\n".join(lines)

    stack_line = (
        "The project uses this stack (from its own SRS): " + stack.strip() + "\n"
        if stack and stack.strip()
        else ""
    )

    role_rule = ""
    if roles:
        names = ", ".join(f"{r['key']} ({r['name']})" for r in roles)
        role_rule = (
            "- Every task gets a role_key, exactly one of: " + names + ". "
            "Choose the role that actually does the work: screens and visual design -> the UI role, "
            "client code -> frontend, server code -> backend, models and prompts -> the AI role, "
            "tests and verification -> the testing role. Never leave role_key empty.\n"
        )

    prompt = (
        "You are a senior software project planner. For EACH module below, create 3 to 6 "
        "concrete development tasks.\n"
        + stack_line
        + "Rules:\n"
        "- Every module must get at least 3 tasks. Never skip a module.\n"
        "- Each task is one deliverable a developer can finish and test. Start titles with a verb. "
        "No vague tasks like 'Testing' or 'Documentation'.\n"
        "- Task titles must be unique across ALL modules (add the module topic if needed).\n"
        "- description is one sentence: what is built and how it is checked.\n"
        "- estimate_hours is an integer from 4 to 24 (a task above 24 hours must be split).\n"
        "- priority: High only for tasks other tasks depend on, otherwise Medium or Low.\n"
        "- depends_on lists EXACT titles of tasks that must finish first. Mostly inside the same "
        "module, and across modules only when it is a real need. A task must never depend on "
        "itself and there must be no cycles.\n"
        "- IMPORTANT: build only what the modules describe. Do not add features the module does "
        "not mention (no search bar, no counters, no dashboards unless they are described).\n"
        "- IMPORTANT: match the architecture the modules describe. If the system has no server, "
        "create NO endpoint, API, database or network tasks. If it has no UI, create no screen "
        "tasks. Never assume a backend exists.\n"
        + role_rule
        + 'Return ONLY a valid JSON list. Each item has: "module_id" (integer), "title", '
        '"description", "estimate_hours", "priority", "depends_on"'
        + (', "role_key"' if roles else "")
        + ".\n\n"
        + listing
    )

    try:
        valid_ids = {m["id"] for m in modules}
        valid_roles = {r["key"] for r in roles} if roles else set()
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
            item = {
                "module_id": int(i["module_id"]),
                "title": title,
                "description": str(i.get("description", "")),
                "estimate_hours": max(4, min(hours, 40)),
                "priority": PRIORITIES.get(str(i.get("priority", "")).lower(), "Medium"),
                "depends_on": [str(d).strip() for d in i.get("depends_on", [])],
            }
            if roles:
                key = str(i.get("role_key", "")).strip().lower()
                item["role_key"] = key if key in valid_roles else ""
            tasks.append(item)

        titles = {t["title"] for t in tasks}
        for t in tasks:
            t["depends_on"] = [d for d in t["depends_on"] if d in titles and d != t["title"]]
        return tasks[:80]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return []
