"""Full SRS writer.

Turns an uploaded proposal (or any project document) into the same per-page SRS
format the team writes by hand: modules at the top level, and inside every module
one block per page with the same fourteen sections, in the same order.

The whole document is built from the model in two passes: first the outline
(modules and their pages), then one call per page for the content.

A third, optional layer wraps the page blocks with what belongs to the document
as a whole: non-functional requirements, one consolidated data model, glossary,
assumptions, constraints, external interfaces, architecture and deployment, and
a traceability matrix computed in code. It adds two model calls at most, and a
failure there degrades one section to a note instead of losing the document.
"""

import re
import time

from app.services.llm import ask_llm_json

SECTIONS = [
    "Page Information",
    "Purpose",
    "UI Components",
    "Buttons",
    "Validations",
    "Functional Requirements",
    "User Flow",
    "Business Rules",
    "API Requirements",
    "Database",
    "Error Messages",
    "Success Message",
    "Acceptance Criteria",
    "Notes",
]

MAX_SOURCE_CHARS = 20000
MIN_MODULES = 4
MAX_MODULES = 9
MIN_PAGES = 3
MAX_PAGES = 6
PAUSE_SECONDS = 10.0


def _trim(text: str, limit: int = MAX_SOURCE_CHARS) -> str:
    cleaned = str(text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit]


def _role_line(roles) -> str:
    names = [str(r.get("name") or r.get("key") or "").strip() for r in (roles or [])]
    names = [n for n in names if n]
    return "The team roles are: " + ", ".join(names) + ".\n" if names else ""


def _one_line(item) -> str:
    """Turn whatever the model returned into one readable line."""
    if not isinstance(item, dict):
        return str(item).strip()
    label = str(item.get("label") or item.get("name") or item.get("field") or "").strip()
    detail = str(
        item.get("action") or item.get("rule") or item.get("text")
        or item.get("description") or ""
    ).strip()
    message = str(item.get("message") or "").strip()
    if message:
        detail = (detail + " (" + message + ")") if detail else message
    if label and detail:
        return label + ": " + detail
    return label or detail


def _as_list(value) -> list:
    if isinstance(value, list):
        items = [_one_line(v) for v in value]
        return [item for item in items if item]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _coded_list(value, prefix: str, module_code: str) -> list:
    items = []
    for index, raw in enumerate(value or [], start=1):
        if isinstance(raw, dict):
            text = str(raw.get("text") or raw.get("description") or "").strip()
            code = str(raw.get("id") or "").strip() or f"{prefix}-{module_code}-{index:02d}"
        else:
            text = re.sub(r"^[A-Za-z]{2,6}-[A-Za-z0-9]{1,6}-\d{1,3}\s*[:\-]\s*", "", str(raw).strip())
            code = f"{prefix}-{module_code}-{index:02d}"
        if text:
            items.append({"id": code, "text": text})
    return items


AW = {"edit", "update", "delete", "remove", "view", "search", "filter",
      "sort", "export", "backup", "restore", "import", "settings", "help",
      "about", "statistics"}
SY = {"edit": ("edit", "update", "modify"), "update": ("edit", "update", "modify"),
      "delete": ("delete", "remove", "archive"), "remove": ("delete", "remove"),
      "view": ("view", "detail", "preview"), "search": ("search", "find", "filter"),
      "filter": ("filter", "search"), "sort": ("sort", "order"),
      "export": ("export", "download", "backup"), "backup": ("backup", "export"),
      "restore": ("restore", "import", "backup"), "import": ("import", "restore"),
      "settings": ("setting", "preference", "config"), "help": ("help", "about"),
      "about": ("about", "help"), "statistics": ("statistic", "summary", "report")}
SW = {"a", "an", "the", "of", "for", "and", "or", "to", "in", "on", "with", "by",
      "view", "screen", "page", "list", "management", "service", "services", "data",
      "options", "option", "settings", "system", "single", "record", "records",
      "details", "detail", "new", "edit", "delete", "create", "add", "update"}


def _kw(t):
    w = re.findall(r"[a-z]+", str(t or "").lower())
    w = [x[:-1] if len(x) > 3 and x.endswith("s") else x for x in w]
    return {x for x in w if x not in SW and len(x) > 2}


def _sib_line(siblings):
    names = [str(s).strip() for s in (siblings or []) if str(s).strip()]
    if not names:
        return ""
    return ("These capability areas already belong to other modules of this "
            "document, so do not plan a page for them here: "
            + "; ".join(names) + ".\n")


def _fl(f):
    f = [str(x).strip() for x in (f or []) if str(x).strip()]
    if not f:
        return ""
    return ("The application must be complete. Every one of these features must be "
            "covered somewhere: " + "; ".join(f) + ".\n")


def plan_features(src, title="", roles=None):
    q = ("List every feature this application needs in order to be complete. For "
         "each kind of record it stores give the whole lifecycle: create, list, "
         "details, edit, delete. Add dashboard, search, settings, backup or export "
         "and restore, and help or about, unless the document rules them out. Never "
         "add what the document rules out: an offline-only app gets no account, "
         "sync, cloud or sharing. Short Title Case phrases. Return ONLY a JSON list "
         "of strings.\n" + _role_line(roles) + "Project: " + (title or "Untitled")
         + "\n\nDocument:\n" + _trim(src))
    data = ask_llm_json(q)
    out = []
    for x in (data if isinstance(data, list) else []):
        t = _one_line(x)[:80]
        if t and t not in out:
            out.append(t)
    return out


def _missing(features, modules):
    """A feature counts as covered only by a page that names its own head word,
    so "Backup Settings Page" no longer covers "Application Settings"."""
    pages = [str(p).lower() for m in modules for p in (m.get("pages") or [])]
    miss = []
    for f in features or []:
        words = re.findall(r"[a-z]+", str(f).lower())
        k = _kw(f)
        head = next((x for x in words if x in k), "")
        act = [x for x in set(words) if x in AW]
        ok = False
        for p in pages:
            if act:
                if head and head not in p:
                    continue
                if any(s in p for x in act for s in SY.get(x, (x,))):
                    ok = True
                    break
            elif k and all(x in p for x in k):
                ok = True
                break
        if not ok:
            miss.append(str(f))
    return miss


_ACT = {"create", "add", "new", "edit", "update", "delete", "remove", "list",
        "view", "search", "filter", "export", "backup", "restore", "import",
        "sort", "detail", "details", "manage", "management", "history"}


def _cap(p):
    """The one capability a page is about, or None when its name is action-qualified."""
    words = re.findall(r"[a-z]+", str(p).lower())
    if any(w in _ACT for w in words):
        return None
    k = _kw(p)
    for w in words:
        if w in k:
            return w
    return None


def _dedupe(modules):
    """Keep one page per capability, in the module whose own name names it."""
    groups = {}
    for mi, m in enumerate(modules):
        for p in m.get("pages") or []:
            c = _cap(p)
            if c:
                groups.setdefault(c, []).append((mi, str(p)))
    drop = set()
    for c, hits in groups.items():
        if len(hits) < 2:
            continue
        named = [h for h in hits
                 if c in re.findall(r"[a-z]+", str(modules[h[0]]["name"]).lower())]
        keep = named[0] if named else hits[0]
        for h in hits:
            if h != keep:
                drop.add(h)
                print("DEDUPE: dropped %s from %s" % (h[1], modules[h[0]]["name"]))
    if not drop:
        return modules
    out = []
    for mi, m in enumerate(modules):
        m["pages"] = [p for p in m["pages"] if (mi, str(p)) not in drop]
        if m["pages"]:
            out.append(m)
    return out


def _owner(f, modules):
    w = _kw(f)
    best, sc = None, 0
    for m in modules:
        h = len(w & _kw(m.get("name") or ""))
        if h > sc:
            best, sc = m, h
    return best, sc


def plan_module_names(source_text: str, project_title: str = "", roles=None,
                      features=None) -> list:
    """First pass: only the module list. Kept small so the JSON never truncates."""
    prompt = (
        "You are a senior software requirements analyst. Read the project document "
        "below and list the modules its software requirements specification needs.\n"
        "Return ONLY valid JSON: a list of objects, each with "
        '"name" (2 to 5 words, Title Case) and "code" (2 to 5 uppercase letters, a '
        "short abbreviation of that module, unique across the list, e.g. AUTH, PROJ, "
        "TASK, DOC, SUP, ADMIN).\n"
        f"Return {MIN_MODULES} to {MAX_MODULES} modules. Cover every capability the "
        "document describes and nothing else. Every module must cover a different "
        "area: never repeat a capability that another module already covers, and do "
        "not add a module only to reach the minimum. Anything the document marks as "
        "out of scope must not appear as a module. Never invent a capability the "
        "document does not mention, for example a server, sync or cloud module for "
        "an app the document describes as offline only. No pages and no "
        "descriptions, "
        "just the module names and their codes.\n"
        "Every module must own its own capability area: never create a module "
        "for a capability that is one page inside another module you list, "
        "such as a map module when the records module already shows a map.\n"
        + _fl(features)
        + _role_line(roles)
        + "Project: " + (project_title or "Untitled") + "\n\nDocument:\n"
        + _trim(source_text)
    )
    modules = []
    for item in ask_llm_json(prompt) or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:80]
        if not name:
            continue
        code = re.sub(r"[^A-Z]", "", str(item.get("code") or "").upper())[:5]
        modules.append({"name": name, "code": code})
        if len(modules) >= MAX_MODULES:
            break
    _unique_codes(modules)
    return modules


def _page_key(name: str) -> str:
    return "".join(re.findall(r"[a-z]", str(name or "").lower()))


def _taken_line(taken) -> str:
    names = [str(t) for t in (taken or []) if t]
    if not names:
        return ""
    return ("These pages are already planned in other modules and must not be "
            "repeated here: " + "; ".join(names) + ".\n")

def plan_pages(module_name: str, source_text: str, roles=None, taken=None,
               features=None, siblings=None) -> list:
    """Second pass: the pages inside one module, one small call per module."""
    prompt = (
        "You are a senior software requirements analyst. Below is one module of a "
        "software requirements specification.\n"
        f"Module: {module_name}\n"
        "List the pages that belong to this module: the screens or feature areas a "
        "user actually works in.\n"
        "Return ONLY valid JSON: a list of strings. Each string is 2 to 5 words, "
        f"Title Case, and names exactly one page. Give {MIN_PAGES} to {MAX_PAGES} "
        "pages. Do not include a page for anything the document does not describe, "
        "for anything the document marks as out of scope, or for a screen that "
        "another module already owns.\n"
        + _fl(features)
        + _sib_line(siblings)
        + ("Never plan a page whose capability an already planned page covers, "
           "even under another name: no second map page, no second export "
           "page.\n")
        + _taken_line(taken)
        + _role_line(roles)
        + "\nDocument:\n" + _trim(source_text)
    )
    taken_keys = {_page_key(t) for t in (taken or [])}
    pages = []
    for item in ask_llm_json(prompt) or []:
        text = _one_line(item)[:80]
        if not text or text in pages or _page_key(text) in taken_keys:
            continue
        pages.append(text)
        if len(pages) >= MAX_PAGES:
            break
    return pages


def plan_modules(source_text: str, project_title: str = "", roles=None) -> list:
    """Whole outline at once, for callers that do not need the page-by-page control."""
    features = plan_features(source_text, project_title, roles)
    print("FEATURES:", len(features))
    modules = plan_module_names(source_text, project_title, roles, features)
    for module in modules:
        module["pages"] = plan_pages(module["name"], source_text, roles)
    return [module for module in modules if module["pages"]]


def _initials(name: str, index: int) -> str:
    letters = "".join(word[0] for word in re.findall(r"[A-Za-z]+", name) if word)
    code = re.sub(r"[^A-Z]", "", letters.upper())[:4]
    return code if len(code) >= 2 else "M%02d" % index


def _unique_codes(modules: list) -> None:
    seen = {}
    for index, module in enumerate(modules, start=1):
        code = module.get("code") or _initials(module["name"], index)
        base, bump = code, 1
        while code in seen:
            bump += 1
            code = (base[:2] + str(bump))[:3]
        seen[code] = True
        module["code"] = code


def write_page(module_name: str, page_name: str, module_code: str,
               source_text: str, roles=None) -> dict:
    """Second pass: the fourteen sections of one page."""
    prompt = (
        "You are a senior software requirements analyst writing one page of a "
        "software requirements specification. Return ONLY one valid JSON object with "
        "exactly these keys, in this order:\n"
        '"page_info" (one string: the route path, who may open the page, what it shows), '
        '"purpose" (one string, 1 to 2 sentences), '
        '"ui_components" (list of strings, each a named element on the page), '
        '"buttons" (list of strings, each "Label: what it does"), '
        '"validations" (list of strings, each a concrete rule with its limit), '
        '"functional_requirements" (one requirement per behaviour the page really has, usually 3 to 9, never padded, each one complete sentence '
        'that starts with "The system shall "), '
        '"user_flow" (list of strings, the steps in order), '
        '"business_rules" (list of 2 to 4 strings, each one rule), '
        '"api_requirements" (list of strings, each "METHOD /path - what it returns"), '
        '"database" (list of strings, each "table_name: key columns"), '
        '"error_messages" (list of strings, each "condition: message", the condition naming the exact failing state, and one for every validation on the page), '
        '"success_message" (one string), '
        '"acceptance_criteria" (list of strings, each checkable), '
        '"notes" (list of strings, may be empty).\n'
        "Use only what the document implies. Do not invent unrelated features. "
        "Every requirement must be testable: no vague words such as fast, easy, "
        "modern, user-friendly or secure at all times. Write only about the page "
        "named above; never describe another screen.\n"
        + _role_line(roles)
        + f"\nModule: {module_name}\nPage: {page_name}\n\nDocument:\n"
        + _trim(source_text)
    )
    data = ask_llm_json(prompt)
    if not isinstance(data, dict):
        raise ValueError("page answer was not an object")

    return {
        "page_info": str(data.get("page_info") or "").strip(),
        "purpose": str(data.get("purpose") or "").strip(),
        "ui_components": _as_list(data.get("ui_components")),
        "buttons": _as_list(data.get("buttons")),
        "validations": _as_list(data.get("validations")),
        "functional_requirements": _coded_list(
            data.get("functional_requirements"), "FR", module_code
        ),
        "user_flow": _as_list(data.get("user_flow")),
        "business_rules": _coded_list(data.get("business_rules"), "BR", module_code),
        "api_requirements": _as_list(data.get("api_requirements")),
        "database": _as_list(data.get("database")),
        "error_messages": _as_list(data.get("error_messages")),
        "success_message": str(data.get("success_message") or "").strip(),
        "acceptance_criteria": _as_list(data.get("acceptance_criteria")),
        "notes": _as_list(data.get("notes")),
    }


# ---------------------------------------------------------------------------
# Document-level layer
#
# The page blocks above describe one screen each. A submission also needs the
# requirements and the structure that belong to the document as a whole:
# non-functional requirements, one consolidated data model, a glossary,
# assumptions, constraints, external interfaces, an architecture section and a
# traceability matrix. This layer wraps the page blocks and changes none of
# them: not one page section and not one FR/BR code.
#
# Only two model calls are added, both optional. A failure degrades that one
# section to a written note; the build still finishes and no page becomes a
# stub.
# ---------------------------------------------------------------------------

NFR_CATEGORIES = ["Performance", "Security", "Reliability", "Usability",
                  "Compatibility", "Maintainability", "Scalability",
                  "Accessibility"]
NFR_MIN = 15
NFR_MAX = 20
DOC_PAUSE_SECONDS = 10.0
MAX_ENTITIES = 40
MAX_GLOSSARY = 20


def _safe_json(prompt: str, label: str):
    """One optional model call. Returns None instead of stopping the build."""
    try:
        return ask_llm_json(prompt)
    except Exception as exc:  # a missing section must never cost the document
        print("DOC %s ERROR: %r" % (label, exc))
        return None


def _clean(value, limit: int = 0) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit] if limit and len(text) > limit else text


def _norm_category(raw) -> str:
    key = re.sub(r"[^a-z]", "", str(raw or "").lower())
    if not key:
        return "General"
    for needle, name in (
        ("access", "Accessibility"),
        ("perform", "Performance"),
        ("efficien", "Performance"),
        ("latenc", "Performance"),
        ("secur", "Security"),
        ("privac", "Security"),
        ("reliab", "Reliability"),
        ("availab", "Reliability"),
        ("offline", "Reliability"),
        ("robust", "Reliability"),
        ("usab", "Usability"),
        ("compat", "Compatibility"),
        ("platform", "Compatibility"),
        ("maintain", "Maintainability"),
        ("scal", "Scalability"),
        ("usability", "Usability"),
    ):
        if needle in key:
            return name
    return "General"


def _nfr_groups(nfrs) -> list:
    """Non-functional requirements in category order, ids ascending inside a group."""
    groups, order = {}, []
    for item in nfrs or []:
        if not isinstance(item, dict) or not item.get("text"):
            continue
        category = str(item.get("category") or "General")
        if category not in groups:
            groups[category] = []
            order.append(category)
        groups[category].append(item)
    order.sort(key=lambda c: (NFR_CATEGORIES.index(c)
                              if c in NFR_CATEGORIES else len(NFR_CATEGORIES), c))
    return [(category, groups[category]) for category in order]


def _build_nfrs(raw) -> list:
    items, seen = [], set()
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict):
            text = entry.get("text") or entry.get("requirement") or entry.get("description")
            category = entry.get("category") or entry.get("type")
        else:
            text, category = entry, ""
        text = re.sub(r"^NFR[-\s]?\d{1,3}\s*[:\-.)]\s*", "", _clean(text), flags=re.I)
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        items.append({"category": _norm_category(category), "text": text})
    items = items[:NFR_MAX]
    # ids follow the category order, so NFR-01..NFR-nn read in groups
    numbered, counter = [], 0
    for _category, group in _nfr_groups(items):
        for item in group:
            counter += 1
            item["id"] = "NFR-%02d" % counter
            numbered.append(item)
    return numbered


def _build_glossary(raw) -> list:
    terms, seen = [], set()
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict):
            term = _clean(entry.get("term") or entry.get("name"), 60)
            definition = _clean(entry.get("definition") or entry.get("meaning"))
        else:
            term, definition = _clean(entry, 60), ""
        if not term or not definition or term.lower() in seen:
            continue
        seen.add(term.lower())
        terms.append({"term": term, "definition": definition})
        if len(terms) >= MAX_GLOSSARY:
            break
    return terms


def _build_strings(raw, limit: int = 12) -> list:
    out = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict):
            text = _clean(entry.get("text") or entry.get("description")
                          or entry.get("name"))
        else:
            text = _clean(entry)
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _build_interfaces(raw) -> list:
    out = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict):
            name = _clean(entry.get("name") or entry.get("interface"), 80)
            kind = _clean(entry.get("type") or entry.get("kind"), 60) or "Software interface"
            detail = _clean(entry.get("detail") or entry.get("description")
                            or entry.get("direction"))
        else:
            name, detail = _clean(entry, 80), ""
            kind = "Software interface"
        if name:
            out.append({"name": name, "type": kind, "detail": detail})
    return out[:10]


# ------------------------------------------------------------------ data model
def _entity_fields(raw):
    """Split one page "Database" entry into (entity name, [fields])."""
    if isinstance(raw, dict):
        name = _clean(raw.get("table") or raw.get("name") or raw.get("entity"), 40)
        fields = raw.get("columns") or raw.get("fields") or raw.get("key_fields") or []
        if isinstance(fields, str):
            fields = [f for f in re.split(r"[,;]", fields) if f.strip()]
        return re.sub(r"\s+", "_", name), [_clean(f) for f in fields if _clean(f)][:24]
    text = _clean(raw).strip("` ")
    if not text:
        return "", []
    head, tail = "", ""
    for separator in (":", " - ", " \u2013 ", " -> ", "->"):
        index = text.find(separator)
        if index > 0:
            head, tail = text[:index], text[index + len(separator):]
            break
    if not head:
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_ ]{0,40}?)\s*[\(\[]([^\)\]]*)[\)\]]", text)
        if match:
            head, tail = match.group(1), match.group(2)
        else:
            parts = text.split(None, 1)
            head, tail = parts[0], (parts[1] if len(parts) > 1 else "")
    name = re.sub(r"^(table|entity|collection)\s+", "", head.strip("` "), flags=re.I)
    name = re.sub(r"\s+", "_", name.strip())[:40]
    fields = [_clean(f).strip("`") for f in re.split(r"[,;]", tail) if _clean(f)]
    return name, fields[:24]


def collect_entities(modules) -> list:
    """Every entity the generated page blocks already name, merged by name."""
    entities, order = {}, []
    for module in modules or []:
        for page in module.get("pages") or []:
            for raw in page.get("database") or []:
                name, fields = _entity_fields(raw)
                if not name:
                    continue
                key = name.lower()
                if key not in entities:
                    entities[key] = {"name": name, "fields": [],
                                     "relationships": [], "sources": []}
                    order.append(key)
                record = entities[key]
                known = {f.lower() for f in record["fields"]}
                for field in fields:
                    if field.lower() not in known:
                        record["fields"].append(field)
                        known.add(field.lower())
                source = "%s / %s" % (module.get("name"), page.get("name"))
                if source not in record["sources"]:
                    record["sources"].append(source)
    return [entities[key] for key in order][:MAX_ENTITIES]


def _merge_relationships(entities, raw) -> None:
    by_key = {}
    for entity in entities:
        by_key[re.sub(r"[^a-z]", "", entity["name"].lower())] = entity
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        key = re.sub(r"[^a-z]", "", _clean(entry.get("name")).lower())
        entity = by_key.get(key)
        if not entity:
            continue
        relations = _build_strings(entry.get("relationships"), 6)
        if relations:
            entity["relationships"] = relations


# ------------------------------------------------------------------- prompts
def _quality_prompt(source_text: str, title: str, roles) -> str:
    return (
        "You are a senior requirements analyst. Write the document-level quality "
        "requirements for this project's software requirements specification.\n"
        "Return ONLY one valid JSON object with exactly these keys:\n"
        '"non_functional_requirements" (a list of %d to %d objects, each '
        '{"category": one of Performance, Security, Reliability, Usability, '
        'Compatibility, Maintainability, Scalability, Accessibility; "text": one '
        'sentence that states a concrete number or bound a tester can check, for '
        'example milliseconds, seconds, megabytes, records, concurrent users, '
        'percent, attempts, browsers, retries or hours}), '
        '"glossary" (a list of 10 to 20 objects {"term": "...", "definition": "one '
        'sentence"}, the domain and technical terms this document itself uses), '
        '"assumptions" (a list of 4 to 8 strings, each something the design assumes '
        'to be true), '
        '"constraints" (a list of 4 to 8 strings, each a limit the build works '
        'inside: platform, technology, hardware, deadline, budget, law), '
        '"external_interfaces" (a list of 3 to 8 objects {"name": "...", "type": one '
        'of User interface, Software interface, Hardware interface, Communication '
        'interface, "detail": what crosses the boundary and in which direction}).\n'
        "Write about this project only. Never import a requirement from another "
        "product. Never repeat a page requirement. Every non-functional requirement "
        "must be checkable, so never use fast, easy, modern or user-friendly without "
        "a number next to it. Return JSON only.\n"
        % (NFR_MIN, NFR_MAX)
        + _role_line(roles)
        + "Project: " + (title or "Untitled")
        + "\n\nDocument:\n" + _trim(source_text)
    )


def _structure_prompt(title: str, modules, entities, interfaces) -> str:
    inventory = "\n".join(
        "- %s: %s" % (entity["name"], ", ".join(entity["fields"][:12]) or "(no fields named)")
        for entity in entities
    ) or "- (none)"
    module_line = "; ".join(str(m.get("name")) for m in modules or [])
    interface_line = "; ".join("%s (%s)" % (i["name"], i["type"]) for i in interfaces) or "(none)"
    return (
        "You are a senior software architect finishing a software requirements "
        "specification. Below are the entities the specification's page database "
        "sections already name, the module list and the external interfaces.\n"
        "Return ONLY one valid JSON object with exactly these keys:\n"
        '"entities" (a list of objects, one for EVERY entity in the list below, each '
        '{"name": the entity name exactly as given, "relationships": a list of 1 to 4 '
        'strings, each "many-to-one <other entity> through <foreign key>"}), '
        '"erd_summary" (a list of 4 to 8 strings: the central entity, the main '
        'aggregates and the paths between them, so a reader gets the shape of the '
        'data without the table), '
        '"architecture" (an object {"overview": 2 to 4 sentences, "components": a list '
        'of 4 to 9 objects {"name": "...", "responsibility": "one sentence"}, '
        '"storage": a list of 3 to 6 strings on how the data is stored, "deployment": '
        'a list of 3 to 6 strings on how the system is run and released}).\n'
        "Use exactly the entities listed: do not add, rename, merge or drop one. "
        "Name a real technology only when the document names it; otherwise describe "
        "the responsibility. Return JSON only.\n"
        "Project: " + (title or "Untitled") + "\n"
        "Modules: " + (module_line or "(none)") + "\n"
        "External interfaces: " + interface_line + "\n\n"
        "Entities named by the pages:\n" + inventory
    )


# --------------------------------------------------------- document assembly
def build_document_sections(source_text: str, project_title: str = "", roles=None,
                            modules=None) -> dict:
    """The document-level layer. Two optional model calls, never a hard failure."""
    modules = modules or []
    document = {
        "non_functional_requirements": [],
        "data_model": {"entities": [], "erd_summary": [], "note": ""},
        "glossary": [],
        "assumptions": [],
        "constraints": [],
        "external_interfaces": [],
        "architecture": {"overview": "", "components": [], "storage": [],
                         "deployment": []},
        "traceability": [],
        "document_notes": [],
    }
    notes = document["document_notes"]
    entities = collect_entities(modules)
    document["data_model"]["entities"] = entities
    if not entities:
        document["data_model"]["note"] = (
            "No page in this document has a Database section that names an entity, "
            "so there is nothing to consolidate."
        )

    # ---- call 1: quality layer
    time.sleep(DOC_PAUSE_SECONDS)
    quality = _safe_json(_quality_prompt(source_text, project_title, roles), "QUALITY")
    if isinstance(quality, dict):
        document["non_functional_requirements"] = _build_nfrs(
            quality.get("non_functional_requirements"))
        document["glossary"] = _build_glossary(quality.get("glossary"))
        document["assumptions"] = _build_strings(quality.get("assumptions"))
        document["constraints"] = _build_strings(quality.get("constraints"))
        document["external_interfaces"] = _build_interfaces(
            quality.get("external_interfaces"))
    else:
        notes.append("The non-functional requirements, glossary, assumptions, "
                     "constraints and external interfaces could not be generated in "
                     "this run; run the generation again to add them. Every page "
                     "block in this document is complete and unaffected.")

    nfrs = document["non_functional_requirements"]
    if nfrs and len(nfrs) < NFR_MIN:
        notes.append("Only %d non-functional requirements were returned (%d to %d "
                     "expected); add the missing ones before submission."
                     % (len(nfrs), NFR_MIN, NFR_MAX))
    flat = [item for item in nfrs if not re.search(r"\d", item["text"])]
    if flat:
        notes.append("These non-functional requirements state no number or bound: "
                     + ", ".join(item["id"] for item in flat) + ".")

    # ---- call 2: structure layer
    time.sleep(DOC_PAUSE_SECONDS)
    structure = _safe_json(
        _structure_prompt(project_title, modules, entities,
                          document["external_interfaces"]), "STRUCTURE")
    if isinstance(structure, dict):
        _merge_relationships(entities, structure.get("entities"))
        document["data_model"]["erd_summary"] = _build_strings(
            structure.get("erd_summary"), 10)
        architecture = structure.get("architecture")
        if isinstance(architecture, dict):
            document["architecture"] = {
                "overview": _clean(architecture.get("overview")),
                "components": [{"name": _clean(c.get("name"), 80),
                                "responsibility": _clean(c.get("responsibility"))}
                               for c in (architecture.get("components") or [])
                               if isinstance(c, dict) and _clean(c.get("name"))],
                "storage": _build_strings(architecture.get("storage")),
                "deployment": _build_strings(architecture.get("deployment")),
            }
        if entities and not any(entity["relationships"] for entity in entities):
            notes.append("The entity relationships could not be derived in this run; "
                         "the entity and field list below is complete.")
    else:
        notes.append("The data-model relationships and the architecture narrative "
                     "could not be generated in this run. The entity and field list "
                     "below was read from the page Database sections and is complete; "
                     "the architecture section was derived from the module list.")

    architecture = document["architecture"]
    if not architecture.get("components"):
        # derived from the document itself, so the section is never empty
        architecture["components"] = [
            {"name": str(module.get("name")),
             "responsibility": "The pages of this module: "
                               + ", ".join(str(p.get("name")) for p in
                                           (module.get("pages") or [])[:6]) + "."}
            for module in modules
        ]
        architecture["storage"] = architecture["storage"] or [
            "One relational database; the entities and their relationships are in "
            "the Data Model section.",
            "Documents the user uploads are stored as files and referenced by the "
            "row that describes them.",
        ]
        architecture["deployment"] = architecture["deployment"] or [
            "A web client talks to one HTTP API; the API owns the database and the "
            "model calls.",
            "The API is started as a single service and reads its configuration "
            "(database location, model provider key) from the environment.",
        ]
        if not architecture.get("overview"):
            architecture["overview"] = (
                "The product is built as %d module(s): %s. Each module owns the pages "
                "listed against it in the Modules and Pages section."
                % (len(modules), "; ".join(str(m.get("name")) for m in modules))
            )

    # ---- traceability matrix, computed in code
    document["traceability"] = build_traceability(modules)
    unmatched = [row for row in document["traceability"] if row["basis"] == "none"]
    if unmatched:
        notes.append("%d of %d functional requirements sit on a page with no "
                     "acceptance criterion, so nothing in the document proves them: "
                     "%s." % (len(unmatched), len(document["traceability"]),
                              ", ".join(row["requirement"] for row in unmatched[:12])
                              + (" ..." if len(unmatched) > 12 else "")))
    loose = [row for row in document["traceability"] if row["basis"] == "page"]
    if loose:
        notes.append("%d of %d functional requirements have no acceptance criterion "
                     "that names them; the matrix points to the page-level criteria "
                     "instead." % (len(loose), len(document["traceability"])))
    return document


_TRACE_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "when", "then",
    "than", "there", "these", "those", "them", "they", "their", "must", "shall",
    "should", "can", "may", "will", "not", "any", "all", "each", "only", "able",
    "allow", "allows", "allowed", "provide", "provides", "display", "displays",
    "show", "shows", "shown", "view", "views", "new", "existing", "same", "own",
    "which", "what", "where", "who", "has", "have", "been", "after", "before",
    "between", "over", "under", "via", "using", "use", "used", "system", "user",
    "users", "page", "screen", "application", "app", "and/or", "one", "two",
    "his", "her", "its", "our", "your", "also", "either", "both", "more", "most",
}


def _trace_words(text) -> set:
    words = set()
    for word in re.findall(r"[a-z]{3,}", str(text or "").lower()):
        if word in _TRACE_STOP:
            continue
        words.add(word[:-1] if len(word) > 4 and word.endswith("s") else word)
    return words


def _trace_match(requirement: str, criteria: list) -> list:
    """The page criteria that share real words with this requirement."""
    wanted = _trace_words(requirement)
    scored = sorted(((len(wanted & _trace_words(c)), i) for i, c in enumerate(criteria)),
                    reverse=True)
    if not scored or scored[0][0] < 2:
        return []
    top = scored[0][0]
    return [criteria[i] for score, i in scored if score >= 2 and score >= top - 1][:3]


def build_traceability(modules) -> list:
    """Every FR id -> module -> page -> the acceptance criteria that prove it."""
    rows = []
    for module in modules or []:
        for page in module.get("pages") or []:
            criteria = [_clean(c) for c in (page.get("acceptance_criteria") or [])
                        if _clean(c)]
            for requirement in page.get("functional_requirements") or []:
                text = str(requirement.get("text") or "").strip()
                matched = _trace_match(text, criteria)
                if matched:
                    basis = "matched"
                elif criteria:
                    basis, matched = "page", criteria[:2]
                else:
                    basis = "none"
                rows.append({"requirement": str(requirement.get("id") or ""),
                             "text": text,
                             "module": str(module.get("name") or ""),
                             "page": str(page.get("name") or ""),
                             "acceptance": matched,
                             "basis": basis})
    return rows


def pdf_document(srs: dict, project_title: str = "") -> dict:
    """The dict render_srs_pdf wants, carrying the document-level sections."""
    srs = srs or {}
    title = project_title or srs.get("project_name") or "Project"
    document = {
        "project_title": title,
        "modules": [{"name": "Module %02d %s" % (number, module["name"]),
                     "pages": module["pages"]}
                    for number, module in enumerate(srs.get("modules") or [], start=1)],
    }
    for key in ("non_functional_requirements", "data_model", "glossary",
                "assumptions", "constraints", "external_interfaces",
                "architecture", "traceability", "document_notes",
                "document_control", "overview"):
        if srs.get(key):
            document[key] = srs[key]
    return document


def module_code(index: int) -> str:
    return f"{index:02d}"


def generate_full_srs(source_text: str, project_title: str = "", roles=None,
                      progress=None) -> dict:
    """Build the outline, then write every page. Returns modules with their pages."""
    features = plan_features(source_text, project_title, roles)
    print("FEATURES:", len(features))
    modules = plan_module_names(source_text, project_title, roles, features)
    if len(modules) < MIN_MODULES:
        again = plan_module_names(source_text, project_title, roles, features)
        if len(again) > len(modules):
            modules = again
    if not modules:
        raise ValueError("the model returned no modules")

    planned = []
    taken = []
    for module in modules:
        sib = [x["name"] for x in modules if x is not module]
        pages = plan_pages(module["name"], source_text, roles, taken, features, sib)
        if not pages:
            pages = plan_pages(module["name"], source_text, roles, taken, features, sib)
        if not pages:
            continue
        module["pages"] = pages
        taken.extend(pages)
        planned.append(module)
    if not planned:
        raise ValueError("the model returned no pages")
    modules = planned
    modules = _dedupe(modules)
    missing = _missing(features, modules)
    if missing:
        extra = []
        for f in missing:
            owner, score = _owner(f, modules)
            if owner is None:
                extra.append(f)
            elif f not in owner["pages"]:
                owner["pages"].append(f)
        if extra:
            modules.append({"name": "Application Settings", "code": "APP",
                            "pages": list(extra)})
        print("COVERAGE: added %d page(s): %s" % (len(missing), "; ".join(missing)))

    total = sum(len(m["pages"]) for m in modules)
    done = 0

    for index, module in enumerate(modules, start=1):
        code = module.get("code") or module_code(index)
        written = []
        for page_name in module["pages"]:
            done += 1
            print("PAGE %d/%d - %s / %s" % (done, total, module["name"], page_name))
            if progress:
                progress(done, total, module["name"], page_name)
            try:
                page = write_page(module["name"], page_name, code, source_text, roles)
            except Exception as exc:  # keep the document going
                print("PAGE ERROR:", repr(exc))
                page = {
                    "page_info": "",
                    "purpose": "",
                    "ui_components": [],
                    "buttons": [],
                    "validations": [],
                    "functional_requirements": [],
                    "user_flow": [],
                    "business_rules": [],
                    "api_requirements": [],
                    "database": [],
                    "error_messages": [],
                    "success_message": "",
                    "acceptance_criteria": [],
                    "notes": ["This page could not be generated: " + str(exc)],
                }
            page["name"] = page_name
            written.append(page)
            time.sleep(PAUSE_SECONDS)
        module["pages"] = written
        _renumber(module)

    document = build_document_sections(source_text, project_title, roles, modules)
    result = {"project_name": project_title or "Project", "modules": modules}
    result.update(document)
    return result


def _renumber(m):
    """Number FR/BR codes once per module so a code never repeats inside it."""
    c = str(m.get("code") or "").strip()
    if not c:
        return
    i = j = 0
    for p in m.get("pages") or []:
        for x in p.get("functional_requirements") or []:
            i += 1
            x["id"] = "FR-%s-%02d" % (c, i)
        for x in p.get("business_rules") or []:
            j += 1
            x["id"] = "BR-%s-%02d" % (c, j)


def _block(title: str, value) -> list:
    lines = [title]
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                lines.append(f"- {item['id']}: {item['text']}")
            else:
                lines.append(f"- {item}")
    elif str(value or "").strip():
        lines.append(str(value).strip())
    if len(lines) == 1:
        lines.append("-")
    lines.append("")
    return lines


def _render_document_sections(document: dict) -> list:
    """The document-level sections, as plain text, before the module blocks."""
    nfrs = document.get("non_functional_requirements") or []
    data_model = document.get("data_model") or {}
    entities = data_model.get("entities") or []
    glossary = document.get("glossary") or []
    assumptions = document.get("assumptions") or []
    constraints = document.get("constraints") or []
    interfaces = document.get("external_interfaces") or []
    architecture = document.get("architecture") or {}
    notes = document.get("document_notes") or []
    if not (nfrs or entities or glossary or assumptions or constraints or interfaces
            or architecture.get("components") or notes):
        return []

    lines = ["", "=" * 60, "DOCUMENT-LEVEL REQUIREMENTS", "=" * 60]
    missing = "- Not generated in this run - see Notes on this document below."
    number = 0

    number += 1
    lines += ["", "%d. NON-FUNCTIONAL REQUIREMENTS" % number]
    if nfrs:
        for category, group in _nfr_groups(nfrs):
            lines += ["", category]
            for item in group:
                lines.append("- %s: %s" % (item["id"], item["text"]))
    else:
        lines.append(missing)

    number += 1
    lines += ["", "%d. DATA MODEL" % number]
    if entities:
        for entity in entities:
            lines += ["", "ENTITY " + entity["name"]]
            if entity.get("fields"):
                lines.append("  fields: " + ", ".join(entity["fields"]))
            for relationship in entity.get("relationships") or []:
                lines.append("  relationship: " + relationship)
            sources = entity.get("sources") or []
            if sources:
                shown = "; ".join(sources[:4])
                if len(sources) > 4:
                    shown += " (+%d more pages)" % (len(sources) - 4)
                lines.append("  used in: " + shown)
        summary = data_model.get("erd_summary") or []
        if summary:
            lines += ["", "ERD SUMMARY"]
            for item in summary:
                lines.append("- " + item)
    else:
        lines.append(data_model.get("note") or "- No entity is named on any page.")

    number += 1
    lines += ["", "%d. GLOSSARY" % number]
    if glossary:
        for entry in glossary:
            lines.append("- %s: %s" % (entry["term"], entry["definition"]))
    else:
        lines.append(missing)

    number += 1
    lines += ["", "%d. ASSUMPTIONS AND CONSTRAINTS" % number]
    lines += ["", "Assumptions"]
    lines += ["- " + item for item in assumptions] or [missing]
    lines += ["", "Constraints"]
    lines += ["- " + item for item in constraints] or [missing]

    number += 1
    lines += ["", "%d. EXTERNAL INTERFACES" % number]
    if interfaces:
        for entry in interfaces:
            lines.append("- %s (%s): %s" % (entry["name"], entry["type"], entry["detail"]))
    else:
        lines.append(missing)

    number += 1
    lines += ["", "%d. ARCHITECTURE AND DEPLOYMENT" % number]
    if architecture.get("overview"):
        lines += ["", architecture["overview"]]
    if architecture.get("components"):
        lines += ["", "COMPONENTS"]
        for component in architecture["components"]:
            lines.append("- %s: %s" % (component["name"], component["responsibility"]))
    if architecture.get("storage"):
        lines += ["", "STORAGE MODEL"]
        lines += ["- " + item for item in architecture["storage"]]
    if architecture.get("deployment"):
        lines += ["", "DEPLOYMENT"]
        lines += ["- " + item for item in architecture["deployment"]]

    if notes:
        lines += ["", "NOTES ON THIS DOCUMENT"]
        lines += ["- " + item for item in notes]

    return lines


def _render_traceability(document: dict) -> list:
    """The traceability matrix, as plain text, after the module blocks."""
    rows = document.get("traceability") or []
    if not rows:
        return []
    lines = ["", "=" * 60, "REQUIREMENTS TRACEABILITY MATRIX", "=" * 60, ""]
    lines.append("Every functional requirement, the module and page that carry it, "
                 "and the acceptance criteria that prove it.")
    for row in rows:
        lines.append("")
        lines.append("%s  [%s / %s]" % (row["requirement"], row["module"], row["page"]))
        lines.append("  requirement: " + row["text"])
        if row["basis"] == "none":
            lines.append("  proves it:   NO ACCEPTANCE CRITERION ON THIS PAGE")
        else:
            for criterion in row["acceptance"]:
                prefix = "  proves it:   " if row["basis"] == "matched" else "  proves it:   (page-level) "
                lines.append(prefix + criterion)
                prefix = "               "
    return lines


def render_srs(project_title: str, modules: list, document: dict = None) -> str:
    """Render the generated modules as the plain-text SRS stored in the database.

    ``document`` is the dict generate_full_srs returns (or build_document_sections).
    Without it the output is exactly the per-page document it has always been.
    """
    document = document or {}
    lines = [
        "SOFTWARE REQUIREMENTS SPECIFICATION",
        "",
        project_title,
        "",
        "MODULES",
    ]
    for index, module in enumerate(modules, start=1):
        lines.append(f"Module {module_code(index)} {module['name']}")

    lines += _render_document_sections(document)

    for index, module in enumerate(modules, start=1):
        lines += ["", "=" * 60, f"Module {module_code(index)} {module['name']}", "=" * 60]
        for page in module["pages"]:
            lines += ["", f"PAGE: {page['name']}", ""]
            lines += _block("1. Page Information", page["page_info"])
            lines += _block("2. Purpose", page["purpose"])
            lines += _block("3. UI Components", page["ui_components"])
            lines += _block("4. Buttons", page["buttons"])
            lines += _block("5. Validations", page["validations"])
            lines += _block("6. Functional Requirements", page["functional_requirements"])
            lines += _block("7. User Flow", page["user_flow"])
            lines += _block("8. Business Rules", page["business_rules"])
            lines += _block("9. API Requirements", page["api_requirements"])
            lines += _block("10. Database", page["database"])
            lines += _block("11. Error Messages", page["error_messages"])
            lines += _block("12. Success Message", page["success_message"])
            lines += _block("13. Acceptance Criteria", page["acceptance_criteria"])
            lines += _block("14. Notes (Optional)", page["notes"])

    lines += _render_traceability(document)

    return "\n".join(lines).strip() + "\n"


def counts(modules: list) -> dict:
    pages = sum(len(m["pages"]) for m in modules)
    requirements = sum(
        len(page["functional_requirements"]) for m in modules for page in m["pages"]
    )
    return {"modules": len(modules), "pages": pages, "requirements": requirements}


def counts_document(srs: dict) -> dict:
    """counts() plus the document-level totals, for the endpoint response."""
    totals = counts((srs or {}).get("modules") or [])
    totals["non_functional_requirements"] = len(
        (srs or {}).get("non_functional_requirements") or [])
    totals["entities"] = len(((srs or {}).get("data_model") or {}).get("entities") or [])
    totals["traceability_rows"] = len((srs or {}).get("traceability") or [])
    return totals
