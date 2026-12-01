import json

from app.services.llm import ask_llm


def build_facts(data: dict, days_available: int | None) -> str:
    items = data["items"]
    critical = [i["title"] for i in items if i["is_critical"]]
    longest = sorted(items, key=lambda i: i["estimate_hours"], reverse=True)[:3]
    total_hours = sum(i["estimate_hours"] for i in items)
    off_path = [i["title"] for i in items if not i["is_critical"]]
    lines = [
        f"Total tasks: {len(items)}",
        f"Total estimated hours: {total_hours}",
        f"Planned duration: {data['total_days']} days",
        "Critical path (any delay here delays the whole project): "
        + ", ".join(critical),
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
        "You are a senior project manager. Based ONLY on these project facts, give "
        "3 to 5 practical recommendations ordered by importance. Return ONLY a valid "
        'JSON list. Each item has "title" (short), "reason" (1 to 2 sentences using '
        'the numbers and task names from the facts) and "priority" (High, Medium or '
        "Low). Do not invent facts.\n\n" + facts
    )
    try:
        raw = ask_llm(prompt).strip()
        raw = raw[raw.find("["): raw.rfind("]") + 1]
        items = json.loads(raw)
        return [
            {
                "title": str(i["title"])[:150],
                "reason": str(i.get("reason", "")),
                "priority": str(i.get("priority", "Medium")),
            }
            for i in items
        ][:6]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return [
            {
                "title": "Protect the critical path",
                "reason": "Delays on critical path tasks delay the whole project.",
                "priority": "High",
            }
        ]