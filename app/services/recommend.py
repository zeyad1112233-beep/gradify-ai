from app.services.llm import ask_llm_json


def build_facts(data: dict, days_available: int | None) -> str:
    items = data["items"]
    critical_items = [i for i in items if i["is_critical"]]
    critical = [i["title"] for i in critical_items]
    critical_hours = sum(i["estimate_hours"] for i in critical_items)
    longest = sorted(items, key=lambda i: i["estimate_hours"], reverse=True)[:3]
    total_hours = sum(i["estimate_hours"] for i in items)
    off_path = [i["title"] for i in items if not i["is_critical"]]
    lines = [
        f"Total tasks: {len(items)}",
        f"Total estimated hours: {total_hours}",
        f"Planned duration: {data['total_days']} days",
        f"Critical path: {len(critical)} tasks, {critical_hours} hours "
        "(any delay here delays the whole project): " + ", ".join(critical),
        "Longest tasks: "
        + ", ".join(f"{t['title']} ({t['estimate_hours']}h)" for t in longest),
        "Tasks with slack (not on critical path): " + ", ".join(off_path),
    ]
    if days_available:
        diff = data["total_days"] - days_available
        if diff > 0:
            lines.append(f"The plan is {diff} days LONGER than the {days_available} days available.")
        else:
            lines.append(f"The plan fits in the {days_available} days available.")
    return "\n".join(lines)


def make_recommendations(facts: str) -> list[dict]:
    prompt = (
        "You are a senior project manager advising a student software team. "
        "Based ONLY on the project facts below, give 3 to 5 practical, specific "
        "recommendations ordered by importance.\n"
        "Rules:\n"
        "- Every recommendation must name at least one task from the facts and "
        "use its numbers (hours, days, counts).\n"
        "- Each recommendation must be a concrete action the team can do this "
        "week (for example: start a task earlier, split it, assign two people, "
        "move spare capacity from a task with slack).\n"
        "- Do NOT mention any tool, product, software or external service "
        "(no Slack, Jira, Trello, etc.). Do not invent facts, dates or people.\n"
        "- Do not give generic advice like 'communicate more' or 'monitor progress'.\n"
        "- priority is High only for critical path tasks or when the plan is "
        "longer than the available days. Otherwise Medium or Low.\n"
        'Return ONLY a valid JSON list. Each item has "title" (max 8 words), "type" (one of Planning, Schedule, Workload, Requirement), '
        '"reason" (1 to 2 sentences), "priority" (High, Medium or Low) and '
        '"action" (an object that changes the project data, or {"type": "none"}).\n'
        'action.type is one of: "set_priority" (value High/Medium/Low), '
        '"set_hours" (value is an integer number of hours), "add_dependency" '
        '(value is another task title from the facts), or "none".\n'
        'action.task must be a task title copied exactly from the facts. '
        'Use "none" when the advice cannot be expressed as one of those changes.\n\n'
        "Project facts:\n" + facts
    )
    try:
        items = ask_llm_json(prompt)
        results = []
        for i in items:
            priority = str(i.get("priority", "Medium")).capitalize()
            if priority not in ("High", "Medium", "Low"):
                priority = "Medium"
            rtype = str(i.get("type", "Planning")).capitalize()
            if rtype not in ("Planning", "Schedule", "Workload", "Requirement"):
                rtype = "Planning"
            results.append(
                {
                    "title": str(i["title"])[:150],
                    "type": rtype,
                    "reason": str(i.get("reason", "")),
                    "priority": priority,
                    "action": i.get("action") if isinstance(i.get("action"), dict) else {"type": "none"},
                }
            )
        return results[:6]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return [
            {
                "title": "Protect the critical path",
                "reason": "Delays on critical path tasks delay the whole project.",
                "priority": "High",
            }
        ]
