"""Guided proposal writer.

Turns a short idea into a full project proposal one question at a time.
The client keeps the conversation and sends it back on every call, so there is
no new table and no migration: the finished proposal is stored as an ordinary
SRSDocument, which means generate-full-srs can read it straight away.
"""

import re

from app.services.llm import ask_llm, ask_llm_json

NEEDED = [
    ("problem", "the problem the project solves and who suffers from it"),
    ("users", "who will actually use it, split into the kinds of user"),
    ("features", "the main things the product must do, at least five"),
    ("stack", "the technologies the team will really use"),
    ("team", "how many people are on the team"),
    ("scope", "what is out of scope for this release, and the deadline"),
]

MAX_TURNS = 8


def _clean_history(history) -> list:
    cleaned = []
    for item in history or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        role = "supervisor" if str(item.get("role") or "user") == "supervisor" else "user"
        cleaned.append({"role": role, "text": text[:2000]})
    return cleaned


def _history_text(history) -> str:
    if not history:
        return "(nothing yet, this is the first message)"
    lines = []
    for item in history:
        who = "Student" if item["role"] == "user" else "Supervisor"
        lines.append(who + ": " + item["text"])
    return "\n".join(lines)


def _needed_text() -> str:
    return "\n".join("- " + name + ": " + hint for name, hint in NEEDED)


def _missing_field(history) -> str:
    """Which of the six things is still missing or too vague. Never asks a question."""
    prompt = (
        "You are a project supervisor checking whether a student has said enough for "
        "a graduation project proposal.\n"
        "The proposal needs exactly these things:\n"
        + _needed_text() + "\n\n"
        "Read the conversation and pick the ONE thing that is still missing or too "
        "vague to write the proposal from. Prefer the earliest one in the list above.\n"
        'Return ONLY valid JSON: {"field": "<one of: problem, users, features, stack, '
        'team, scope, done>"}. Use "done" only when every one of them is clear enough '
        "to write a proposal from.\n\n"
        "Conversation:\n" + _history_text(history)
    )
    data = ask_llm_json(prompt)
    field = ""
    if isinstance(data, dict):
        field = str(data.get("field") or "").strip().lower()
    known = [name for name, _ in NEEDED]
    return field if field in known or field == "done" else "problem"


def _question_for(field: str, history) -> str:
    """One short question about one thing, in the student's own dialect."""
    hint = dict(NEEDED).get(field, "")
    prompt = (
        "You are a friendly project supervisor talking to a student about their "
        "graduation project proposal.\n"
        f"Ask the student one question that gets them to tell you about: {hint}.\n"
        "Rules: one sentence only. One question mark. Do not ask about anything "
        "else. Do not add a second clause, a list or an example request. Do not "
        "repeat anything they already told you. At most 18 words. Write it in the "
        "same language and dialect the student used, the way you would say it out "
        "loud.\n\n"
        "Conversation so far:\n" + _history_text(history)
    )
    text = ask_llm(prompt) or ""
    return _tidy_question(text, field)


FALLBACK_QUESTIONS = {
    "problem": "إيه المشكلة اللي عايز المشروع ده يحلها؟",
    "users": "مين اللي هيستخدم النظام ده بالظبط؟",
    "features": "إيه أهم خمس حاجات عايز النظام يعملها؟",
    "stack": "إيه التقنيات اللي هتستخدمها في المشروع؟",
    "team": "التيم كام واحد؟",
    "scope": "إيه اللي بره نطاق المشروع في النسخة دي؟",
}


def _tidy_question(text: str, field: str = "problem") -> str:
    """Accept the model's question only when it is one clean sentence."""
    fallback = FALLBACK_QUESTIONS.get(field, FALLBACK_QUESTIONS["problem"])
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip().strip('"').strip()
    if not cleaned:
        return fallback
    for separator in ("،", ",", "؛"):
        if separator in cleaned:
            return fallback
    for mark in ("؟", "?"):
        if mark in cleaned:
            cleaned = cleaned.split(mark)[0].strip()
    words = cleaned.split()
    if len(words) < 5 or len(cleaned) < 18:
        return fallback
    if len(words) > 20:
        return fallback
    return cleaned.rstrip(" .!") + "؟"


def next_step(history) -> dict:
    """Ask the single most useful next question, or say the picture is complete."""
    history = _clean_history(history)
    if len([h for h in history if h["role"] == "user"]) >= MAX_TURNS:
        return {"done": True, "field": "done", "question": ""}

    field = _missing_field(history)
    if field == "done":
        return {"done": True, "field": "done", "question": ""}

    question = FALLBACK_QUESTIONS.get(field, FALLBACK_QUESTIONS["problem"])
    return {"done": False, "field": field, "question": question}


def build_proposal(history, title: str = "") -> str:
    """Write the proposal itself from everything the student has said."""
    history = _clean_history(history)
    prompt = (
        "Write the project proposal described in the conversation below. It is a "
        "graduation project proposal for a university faculty.\n"
        "Plain text, no markdown symbols, no bold, no bullets with asterisks. "
        "Use these numbered headings, in this order, and nothing else:\n"
        "1. Project Title\n2. Problem Statement\n3. Objectives\n4. Target Users\n"
        "5. Main Features\n6. Technology Stack\n7. Team and Roles\n"
        "8. Scope and Out of Scope\n9. Risks\n10. Timeline\n\n"
        "Rules: use only what the conversation says. Where the student did not "
        "say something, write [to be confirmed] instead of inventing it. Under "
        "Main Features write 6 to 10 numbered features, each one sentence. "
        "700 to 1000 words in total. Write in the same language the student used. "
        + (("Suggested project name: " + title + "\n\n") if title else "\n")
        + "Conversation:\n" + _history_text(history)
    )
    text = ask_llm(prompt)
    text = re.sub(r"\*\*|__|^#+\s*", "", text or "").strip()
    if not text:
        raise ValueError("the model returned an empty proposal")
    return text


import json as J
import os as O


def _f(p):
    d = O.path.join(O.path.dirname(O.path.dirname(O.path.dirname(O.path.abspath(__file__)))), "uploads")
    O.makedirs(d, exist_ok=True)
    return O.path.join(d, "pc%s.json" % p)


def advance(p, m, h=None):
    try:
        s = J.load(open(_f(p), encoding="utf-8"))
    except Exception:
        s = [x for x in (h or []) if isinstance(x, dict)]
    if (m or "").strip():
        s.append({"role": "user", "text": m.strip()})
    J.dump(s, open(_f(p), "w", encoding="utf-8"), ensure_ascii=False)
    return s
