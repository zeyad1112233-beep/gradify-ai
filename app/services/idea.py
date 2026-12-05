"""Idea -> SRS.

Turns a short project idea into a structured SRS that the existing pipeline
(analyze -> modules -> tasks -> roadmap) can consume without changes.

The generated SRS is stored in SRSDocument.extracted_text, so everything
downstream keeps working exactly as it does for an uploaded file.
"""

import re

from app.services.llm import ask_llm_json

MAX_IDEA_CHARS = 2000
MAX_ROLES = 12
MIN_REQUIREMENTS = 8
MAX_REQUIREMENTS = 40

DEFAULT_ROLES = [
    {"key": "ui", "name": "UI Design"},
    {"key": "frontend", "name": "Frontend"},
    {"key": "backend", "name": "Backend"},
    {"key": "ai", "name": "AI"},
    {"key": "qa", "name": "Testing"},
]

EXAMPLE = """{
  "project_name": "Short project name",
  "summary": "3 sentences describing what the system does and for whom.",
  "actors": [{"name": "Student", "description": "One sentence about this user."}],
  "functional_requirements": [
    {"id": "FR-01", "title": "Short title", "description": "The system shall ...",
     "actor": "Student", "priority": "Must"}
  ],
  "non_functional_requirements": [
    {"id": "NFR-01", "category": "Security", "description": "The system shall ..."}
  ],
  "modules": [
    {"name": "2 to 4 words", "description": "One sentence.",
     "covers": ["FR-01", "FR-02"]}
  ],
  "suggested_stack": {"frontend": "...", "backend": "...", "database": "...", "ai": "..."},
  "assumptions": ["Anything you had to assume because the idea did not say it."]
}"""


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def slug(value: str) -> str:
    value = str(value or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    return value[:30]


def normalize_roles(roles) -> list[dict]:
    """Accept ['Backend', ...] or [{'key': 'backend', 'name': 'Backend'}, ...]."""
    clean: list[dict] = []
    seen: set[str] = set()

    for item in (roles or [])[:MAX_ROLES]:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("key") or "").strip()
            key = slug(item.get("key") or name)
        else:
            name = str(item).strip()
            key = slug(name)
        if not key or key in seen:
            continue
        seen.add(key)
        clean.append({"key": key, "name": name or key.replace("_", " ").title()})

    return clean or [dict(role) for role in DEFAULT_ROLES]


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def _str(value, limit: int = 2000) -> str:
    return str(value or "").strip()[:limit]


# --------------------------------------------------------------------------
# prompt
# --------------------------------------------------------------------------

def _build_prompt(idea: str, team_size: int, roles: list[dict], previous_error: str = "") -> str:
    role_line = ", ".join(f"{r['name']}" for r in roles)
    retry = ""
    if previous_error:
        retry = (
            "\n\nYOUR PREVIOUS ANSWER WAS REJECTED. Reason: "
            + previous_error
            + "\nFix that and return the corrected JSON."
        )

    return (
        "You are a senior software requirements analyst. Turn the project idea below "
        "into a complete, professional SRS.\n\n"
        "THE IDEA:\n" + idea + "\n\n"
        "TEAM: " + str(team_size) + " people, with these roles: " + role_line + "\n\n"
        "RULES:\n"
        "1. Write only what the idea implies. Never add features the idea did not ask for "
        "(no payments, no AI, no admin panel, no login unless the idea needs them).\n"
        "2. If the idea is vague, do NOT invent details. Put them in 'assumptions' as "
        "short statements the team can confirm or reject.\n"
        "3. Never invent hardware models, prices, vendor names or delivery dates.\n"
        "4. Each functional requirement is ONE testable sentence starting with "
        "\"The system shall\". Between " + str(MIN_REQUIREMENTS) + " and "
        + str(MAX_REQUIREMENTS) + " of them, no duplicates.\n"
        "5. 'actors' are the people who use the system (patient, admin, driver). "
        "They are NOT work roles (frontend, backend). Keep them separate.\n"
        "6. Every functional requirement id must appear in at least one module's "
        "'covers'. Every module covers at least one requirement.\n"
        "7. Modules are capabilities, not layers. 3 to 8 modules.\n"
        "8. priority is exactly one of: Must, Should, Could.\n"
        "9. Match the size of the plan to the size of the idea. A one-screen app is "
        "not a three-month project.\n"
        "10. Write in English, even when the idea is written in Arabic.\n\n"
        "Return ONLY valid JSON in exactly this shape:\n" + EXAMPLE + retry
    )


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------

def validate_srs(data) -> dict:
    """Return a cleaned SRS dict, or raise ValueError with a readable reason."""
    if not isinstance(data, dict):
        raise ValueError("the answer was not a JSON object")

    name = _str(data.get("project_name"), 120)
    if not name:
        raise ValueError("project_name is missing")

    actors = []
    for item in _as_list(data.get("actors"))[:20]:
        actor = _str(item.get("name") if isinstance(item, dict) else item, 80)
        if actor:
            actors.append(
                {
                    "name": actor,
                    "description": _str(item.get("description"), 300)
                    if isinstance(item, dict) else "",
                }
            )
    if not actors:
        raise ValueError("actors is empty")

    requirements = []
    seen_ids = set()
    for index, item in enumerate(_as_list(data.get("functional_requirements")), start=1):
        if not isinstance(item, dict):
            continue
        text = _str(item.get("description"), 600)
        if not text:
            continue
        req_id = _str(item.get("id"), 12) or f"FR-{index:02d}"
        if req_id in seen_ids:
            req_id = f"FR-{index:02d}"
        seen_ids.add(req_id)
        priority = _str(item.get("priority"), 10).capitalize()
        requirements.append(
            {
                "id": req_id,
                "title": _str(item.get("title"), 120) or text[:60],
                "description": text,
                "actor": _str(item.get("actor"), 80),
                "priority": priority if priority in {"Must", "Should", "Could"} else "Must",
            }
        )

    if len(requirements) < 3:
        raise ValueError("fewer than 3 functional requirements were returned")

    valid_ids = {r["id"] for r in requirements}

    modules = []
    covered: set[str] = set()
    for item in _as_list(data.get("modules"))[:12]:
        if not isinstance(item, dict):
            continue
        mod_name = _str(item.get("name"), 100)
        if not mod_name:
            continue
        covers = [c for c in (_str(x, 12) for x in _as_list(item.get("covers"))) if c in valid_ids]
        covered.update(covers)
        modules.append(
            {
                "name": mod_name,
                "description": _str(item.get("description"), 400),
                "covers": covers,
            }
        )

    if not modules:
        raise ValueError("modules is empty")

    missing = valid_ids - covered
    if missing:
        raise ValueError(
            "these requirements are not covered by any module: "
            + ", ".join(sorted(missing)[:10])
        )

    nfrs = []
    for index, item in enumerate(_as_list(data.get("non_functional_requirements")), start=1):
        if not isinstance(item, dict):
            continue
        text = _str(item.get("description"), 400)
        if text:
            nfrs.append(
                {
                    "id": _str(item.get("id"), 12) or f"NFR-{index:02d}",
                    "category": _str(item.get("category"), 40) or "General",
                    "description": text,
                }
            )

    stack = data.get("suggested_stack") if isinstance(data.get("suggested_stack"), dict) else {}
    assumptions = [_str(a, 300) for a in _as_list(data.get("assumptions")) if _str(a, 300)]

    return {
        "project_name": name,
        "summary": _str(data.get("summary"), 1200),
        "actors": actors,
        "functional_requirements": requirements,
        "non_functional_requirements": nfrs,
        "modules": modules,
        "suggested_stack": {str(k): _str(v, 80) for k, v in list(stack.items())[:8]},
        "assumptions": assumptions[:10],
    }


# --------------------------------------------------------------------------
# main entry point
# --------------------------------------------------------------------------

def idea_to_srs(idea: str, team_size: int = 5, roles=None) -> dict:
    """Generate a validated SRS dict from a short idea. Raises on failure."""
    idea = _str(idea, MAX_IDEA_CHARS)
    if len(idea) < 10:
        raise ValueError("the idea is too short to plan from")

    clean_roles = normalize_roles(roles)
    try:
        team_size = max(1, min(int(team_size or 5), 50))
    except (TypeError, ValueError):
        team_size = 5

    error = ""
    for attempt in range(2):
        data = ask_llm_json(_build_prompt(idea, team_size, clean_roles, error))
        try:
            return validate_srs(data)
        except ValueError as exc:
            error = str(exc)
            print("IDEA SRS ATTEMPT", attempt + 1, "REJECTED:", error)

    raise ValueError("could not generate a valid SRS: " + error)


def srs_to_text(srs: dict) -> str:
    """Render the SRS as plain text for SRSDocument.extracted_text.

    Written in 'The system shall ...' form so the existing analyze step
    (both the LLM path and the regex fallback) reads it correctly.
    """
    lines = [
        "SOFTWARE REQUIREMENTS SPECIFICATION",
        "",
        "1. OVERVIEW",
        srs["project_name"],
        "",
        srs.get("summary", ""),
        "",
        "2. ACTORS",
    ]
    for actor in srs["actors"]:
        lines.append(f"- {actor['name']}: {actor['description']}".rstrip(": "))

    lines += ["", "3. FUNCTIONAL REQUIREMENTS"]
    for req in srs["functional_requirements"]:
        lines.append(f"{req['id']} [{req['priority']}] {req['title']}")
        lines.append(f"The system shall {req['description']}" if not req["description"]
                     .lower().startswith("the system") else req["description"])
        if req["actor"]:
            lines.append(f"Actor: {req['actor']}")

    if srs["non_functional_requirements"]:
        lines += ["", "4. NON-FUNCTIONAL REQUIREMENTS"]
        for nfr in srs["non_functional_requirements"]:
            lines.append(f"{nfr['id']} [{nfr['category']}] {nfr['description']}")

    lines += ["", "5. MODULES"]
    for module in srs["modules"]:
        covers = ", ".join(module["covers"]) or "none"
        lines.append(f"- {module['name']}: {module['description']} (covers {covers})")

    if srs["suggested_stack"]:
        lines += ["", "6. SUGGESTED STACK"]
        for key, value in srs["suggested_stack"].items():
            lines.append(f"- {key}: {value}")

    if srs["assumptions"]:
        lines += ["", "7. ASSUMPTIONS"]
        for item in srs["assumptions"]:
            lines.append(f"- {item}")

    return "\n".join(line for line in lines if line is not None)
