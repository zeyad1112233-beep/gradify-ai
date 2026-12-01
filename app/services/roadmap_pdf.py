from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def build_roadmap_pdf(data: dict, project_name: str) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Project Roadmap - " + str(project_name), styles["Title"]),
        Spacer(1, 8),
    ]

    line = "Total days: " + str(data.get("total_days", ""))
    line += "     |     Finish date: " + str(data.get("finish_date") or "-")
    story.append(Paragraph(line, styles["Normal"]))

    if data.get("warning"):
        story.append(Paragraph("Warning: " + str(data["warning"]), styles["Normal"]))
    story.append(Spacer(1, 12))

    rows = [["#", "Task", "Module", "Start", "End", "Hours", "Critical"]]
    for i, item in enumerate(data.get("items", []), start=1):
        rows.append(
            [
                str(i),
                str(item.get("title", "")),
                str(item.get("module_id", "")),
                str(item.get("start_date") or "-"),
                str(item.get("end_date") or "-"),
                str(item.get("estimate_hours", "")),
                "Yes" if item.get("is_critical") else "",
            ]
        )

    table = Table(rows, repeatRows=1, colWidths=[12 * mm, 95 * mm, 20 * mm, 28 * mm, 28 * mm, 18 * mm, 20 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9ca3af")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
            ]
        )
    )
    story.append(table)

    milestones = data.get("milestones") or []
    if milestones:
        story.append(Spacer(1, 14))
        story.append(Paragraph("Milestones", styles["Heading2"]))
        mrows = [["#", "Module", "Start day", "End day", "End date"]]
        for i, m in enumerate(milestones, start=1):
            mrows.append(
                [
                    str(i),
                    str(m.get("module_id", "")),
                    str(m.get("start_day", "")),
                    str(m.get("end_day", "")),
                    str(m.get("end_date") or "-"),
                ]
            )
        mtable = Table(mrows, repeatRows=1, colWidths=[12 * mm, 30 * mm, 30 * mm, 30 * mm, 35 * mm])
        mtable.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#374151")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9ca3af")),
                ]
            )
        )
        story.append(mtable)

    doc.build(story)
    return buffer.getvalue()

