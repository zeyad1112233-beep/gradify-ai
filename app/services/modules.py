from app.services.llm import ask_llm_json

PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}

EXAMPLE = (
    '[{"name": "Module name", "description": "One sentence.", '
    '"priority": "High", "requirement_ids": [1, 2], '
    '"depends_on": [], "reasoning": "One sentence why."}]'
)


def generate_modules(requirements: list[str]) -> list[dict]:
    numbered = "\n".join(f"{i}. {r}" for i, r in enumerate(requirements, start=1))
    prompt = (
        "You are a senior software architect. Convert the requirements below "
        "into 8 to 12 focused project modules, one per major capability "
        "a user can perform or the system must provide.\n"
        "- A module must cover at most 8 requirements. Split bigger groups.\n"
        "Rules:\n"
        "- Module names must be 2 to 4 words, in Title Case, descriptive and unique "
        "(for example: SRS Upload and Validation).\n"
        "- priority is exactly one of: High, Medium, Low.\n"
        "- requirement_ids lists the requirement numbers each module covers. "
        "Every requirement must belong to at least one module.\n"
        "- depends_on lists names of other modules only when there is a real "
        "architectural constraint, otherwise an empty list. No circular dependencies.\n"
        "- reasoning is one short sentence explaining the grouping.\n"
        "- Use only the requirements given. Do not invent features.\n"
        "- Never turn a non-functional requirement into a module. Performance, reliability, security, usability, scalability, availability, maintainability, compatibility, accessibility, portability, offline behaviour, response time and data integrity are quality constraints on every module, not capabilities. Attach them to the module they constrain instead.\n"
        "- Every module must be something a user or the code can DO. If a name reads like a quality goal (for example Performance Optimization), it is not a module.\n"
        "Return ONLY a valid JSON list in exactly this format:\n"
        + EXAMPLE
        + "\n\nRequirements:\n"
        + numbered
    )
    try:
        items = ask_llm_json(prompt)

        modules = []
        seen = set()
        for item in items:
            name = str(item["name"]).strip()[:100]
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            ids = [
                int(i) for i in item.get("requirement_ids", [])
                if 1 <= int(i) <= len(requirements)
            ]
            modules.append(
                {
                    "name": name,
                    "description": str(item.get("description", "")),
                    "priority": PRIORITIES.get(
                        str(item.get("priority", "")).lower(), "Medium"
                    ),
                    "requirements": [requirements[i - 1] for i in ids],
                    "depends_on": [str(d) for d in item.get("depends_on", [])],
                    "reasoning": str(item.get("reasoning", "")),
                }
            )

        names = {m["name"] for m in modules}
        for m in modules:
            m["depends_on"] = [d for d in m["depends_on"] if d in names and d != m["name"]]
        return modules[:12]
    except Exception as e:
        print("LLM ERROR:", repr(e))
        return []
