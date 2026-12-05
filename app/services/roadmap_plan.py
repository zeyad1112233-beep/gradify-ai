from datetime import timedelta

HOURS_PER_DAY = 6


def _day_to_date(start_date, day):
    return start_date + timedelta(days=day - 1) if start_date else None


def detect_conflicts(items, roles, deadline=None, start_date=None):
    conflicts = []
    if deadline and items:
        finish = max(i["end_date"] for i in items if i.get("end_date"))
        if finish and finish > deadline:
            late = (finish - deadline).days
            conflicts.append({
                "type": "deadline_overrun",
                "message": "Project finishes " + finish.isoformat() + ", " + str(late) + " days after the deadline",
                "task_ids": [],
            })
    per_role_day = {}
    for i in items:
        role = roles.get(i["task_id"]) or "Unassigned"
        span = max(1, i["end_day"] - i["start_day"] + 1)
        hours = (i.get("estimate_hours") or 0) / span
        for d in range(i["start_day"], i["end_day"] + 1):
            key = (role, d)
            per_role_day[key] = per_role_day.get(key, 0) + hours
    for role, d in sorted(per_role_day, key=lambda k: (k[1], k[0])):
        h = per_role_day[(role, d)]
        if h > HOURS_PER_DAY:
            conflicts.append({
                "type": "over_allocation",
                "message": role + " has " + str(round(h, 1)) + "h on day " + str(d),
                "role": role,
                "day": d,
                "date": _day_to_date(start_date, d),
            })
    return conflicts


def build_milestones(items, module_names, start_date):
    ends = {}
    for i in items:
        ends[i["module_id"]] = max(ends.get(i["module_id"], 0), i["end_day"])
    out = []
    for mid, day in sorted(ends.items(), key=lambda kv: kv[1]):
        out.append({
            "name": (module_names.get(mid) or ("Module " + str(mid))) + " complete",
            "due_date": _day_to_date(start_date, day),
            "status": "Pending",
            "module_id": mid,
        })
    if items:
        out.append({
            "name": "Project delivery",
            "due_date": _day_to_date(start_date, max(ends.values())),
            "status": "Pending",
            "module_id": None,
        })
    return out


def level_by_role(items, roles):
    placed = {}
    free = {}
    for i in sorted(items, key=lambda x: (x["start_day"], x["end_day"])):
        role = roles.get(i["task_id"]) or "Unassigned"
        span = max(1, i["end_day"] - i["start_day"] + 1)
        start = i["start_day"]
        for d in i["depends_on"]:
            dep = placed.get(d)
            if dep:
                start = max(start, dep["end_day"] + 1)
        start = max(start, free.get(role, 1))
        end = start + span - 1
        i["start_day"] = start
        i["end_day"] = end
        free[role] = end + 1
        placed[i["title"]] = i
    return items
