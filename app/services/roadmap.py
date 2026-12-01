import math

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