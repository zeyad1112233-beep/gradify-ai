"""Apply an accepted recommendation to the project data."""
import json

from app.models import ProjectTask



def _find_task(db, project_id, title):
    if not title:
        return None
    rows = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    low = str(title).strip().lower()
    if not low:
        return None
    for t in rows:
        if (t.title or "").strip().lower() == low:
            return t
    for t in rows:
        if low in (t.title or "").lower():
            return t
    return None


def apply_action(db, rec):
    """Execute rec.action. Returns a short sentence, or "" when nothing ran."""
    try:
        action = json.loads(rec.action or "{}")
    except Exception:
        return ""
    if not isinstance(action, dict):
        return ""
    kind = str(action.get("type") or "none").strip().lower()
    if kind == "none":
        return ""
    task = _find_task(db, rec.project_id, action.get("task"))
    if task is None:
        return "Could not apply: no task matched " + repr(action.get("task")) + "."
    value = action.get("value")
    if kind == "set_priority":
        priority = str(value or "").strip().capitalize()
        if priority not in ("High", "Medium", "Low"):
            return ""
        if (task.priority or "Medium") == priority:
            return ""
        task.priority = priority
        db.commit()
        return "Applied: " + task.title + " priority set to " + priority + "."
    if kind == "set_hours":
        try:
            hours = int(float(value))
        except (TypeError, ValueError):
            return ""
        if hours <= 0 or hours > 400:
            return ""
        if task.estimate_hours == hours:
            return ""
        task.estimate_hours = hours
        db.commit()
        return "Applied: " + task.title + " estimate set to " + str(hours) + "h."
    if kind == "add_dependency":
        dep = str(value or "").strip()
        if not dep:
            return ""
        deps = json.loads(task.depends_on or "[]")
        if dep in deps:
            return ""
        deps.append(dep)
        task.depends_on = json.dumps(deps)
        db.commit()
        return "Applied: " + task.title + " now depends on " + dep + "."
    return ""
