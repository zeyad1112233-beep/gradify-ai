import math
from datetime import timedelta

HOURS_PER_DAY = 6


def build_roadmap(tasks: list[dict]) -> list[dict]:
    titles = {t["title"] for t in tasks}
    end_day = {}
    result = []
    remaining = list(tasks)

    def place(task, start):
        days = max(1, math.ceil(task["estimate_hours"] / HOURS_PER_DAY))
        end_day[task["title"]] = start + days
        result.append({**task, "start_day": start + 1, "end_day": start + days})

    while remaining:
        progressed = False
        for task in list(remaining):
            deps = [d for d in task["depends_on"] if d in titles]
            if all(d in end_day for d in deps):
                start = max((end_day[d] for d in deps), default=0)
                place(task, start)
                remaining.remove(task)
                progressed = True
        if not progressed:
            for task in remaining:
                place(task, 0)
            break

    return result



def enrich(items: list[dict], start_date=None) -> dict:
    by_title = {i["title"]: i for i in items}
    last = max(items, key=lambda i: i["end_day"])
    project_end = last["end_day"]
    dependents = {i["title"]: [] for i in items}
    for i in items:
        for d in i["depends_on"]:
            if d in dependents:
                dependents[d].append(i)
    ls = {}
    for i in sorted(items, key=lambda x: -x["end_day"]):
        kids = [k for k in dependents[i["title"]] if k["title"] in ls]
        latest = min([ls[k["title"]] - 1 for k in kids]) if kids else project_end
        dur = i["end_day"] - i["start_day"] + 1
        ls[i["title"]] = latest - dur + 1
    critical = {i["title"] for i in items if ls[i["title"]] <= i["start_day"]}

    def to_date(day):
        return start_date + timedelta(days=day - 1) if start_date else None

    for i in items:
        i["is_critical"] = i["title"] in critical
        i["start_date"] = to_date(i["start_day"])
        i["end_date"] = to_date(i["end_day"])

    modules = {}
    for i in items:
        m = modules.setdefault(i["module_id"], {"start": i["start_day"], "end": i["end_day"]})
        m["start"] = min(m["start"], i["start_day"])
        m["end"] = max(m["end"], i["end_day"])
    milestones = [
        {"module_id": k, "start_day": v["start"], "end_day": v["end"], "end_date": to_date(v["end"])}
        for k, v in sorted(modules.items(), key=lambda kv: kv[1]["end"])
    ]
    return {
        "total_days": last["end_day"],
        "finish_date": to_date(last["end_day"]),
        "milestones": milestones,
        "items": items,
    }
