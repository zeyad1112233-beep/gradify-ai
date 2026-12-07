"""Gantt chart export (SRS 5-FR-06).

Builds an SVG image from the roadmap data so the roadmap can be saved or
printed as a Gantt picture without adding a drawing dependency.
"""
from xml.sax.saxutils import escape

LABEL_W = 320
CHART_W = 660
ROW_H = 22
TOP = 56


def build_gantt_svg(data: dict, project_name: str) -> str:
    items = data.get("items", [])
    total = max(1, int(data.get("total_days") or 1))
    height = TOP + ROW_H * len(items) + 40
    width = LABEL_W + CHART_W + 20
    day_w = CHART_W / total

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
        'font-family="Helvetica, Arial, sans-serif">' % (width, height),
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="10" y="26" font-size="16" font-weight="bold">%s - Gantt</text>'
        % escape(str(project_name)),
        '<text x="10" y="44" font-size="11" fill="#4b5563">%d days, finish %s</text>'
        % (total, escape(str(data.get("finish_date") or "-"))),
    ]

    day = 0
    while day <= total:
        x = LABEL_W + day * day_w
        out.append(
            '<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e5e7eb"/>'
            % (x, TOP - 6, x, height - 30)
        )
        out.append(
            '<text x="%.1f" y="%d" font-size="9" fill="#6b7280">%d</text>'
            % (x + 2, TOP - 10, day)
        )
        day += 7

    for index, item in enumerate(items):
        y = TOP + index * ROW_H
        title = str(item.get("title", ""))
        if len(title) > 46:
            title = title[:45] + "..."
        out.append('<text x="10" y="%d" font-size="10">%s</text>' % (y + 14, escape(title)))
        start = int(item.get("start_day") or 1)
        end = int(item.get("end_day") or start)
        x = LABEL_W + (start - 1) * day_w
        bar_w = max(2.0, (end - start + 1) * day_w - 2)
        colour = "#dc2626" if item.get("is_critical") else "#2563eb"
        out.append(
            '<rect x="%.1f" y="%d" width="%.1f" height="14" rx="2" fill="%s"/>'
            % (x, y + 4, bar_w, colour)
        )
        out.append(
            '<text x="%.1f" y="%d" font-size="9" fill="#374151">%sh</text>'
            % (x + bar_w + 4, y + 14, escape(str(item.get("estimate_hours", ""))))
        )

    out.append("</svg>")
    return "".join(out)
