# -*- coding: utf-8 -*-
"""Render a Software Requirements Specification to PDF.

    render_srs_pdf(doc, out_path) -> out_path

Standard library and reportlab only; the Helvetica family is built in, so
nothing is installed, read or templated at run time. The layout mirrors the
Blueprint SRS: cover with a document-control table, contents with page
numbers, one block per page carrying the fourteen numbered sections, and a
footer with the document title and the page number.

The document-level sections (non-functional requirements, data model, glossary,
assumptions and constraints, external interfaces, architecture and deployment)
render before the module blocks, and the traceability matrix renders after
them. Every one of them is optional: a key that is absent or empty simply does
not render, so an older document renders exactly as it did before.
"""

import datetime
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

__all__ = ["render_srs_pdf"]

# ----------------------------------------------------------------- palette
_NAVY = colors.HexColor("#1B2A4A")
_ACCENT = colors.HexColor("#2F5597")
_GRID = colors.HexColor("#BFC7D5")
_HEAD_BG = colors.HexColor("#E4E9F2")
_LIGHT = colors.HexColor("#F5F7FB")
_MUTED = colors.HexColor("#5A6478")
_TEXT = colors.HexColor("#1A1F2B")

_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"]

_SECTIONS = [
    "Page Information", "Purpose", "UI Components", "Buttons", "Validations",
    "Functional Requirements", "User Flow", "Business Rules",
    "API Requirements", "Database", "Error Messages", "Success Message",
    "Acceptance Criteria", "Notes",
]

_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "WS", "HEAD", "OPTIONS"}


# ----------------------------------------------------------------- helpers
def _text(value):
    """Coerce any value to a clean string; None and containers become ''."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return "; ".join(_text(v) for v in value)
    if isinstance(value, dict):
        return "; ".join("%s: %s" % (k, _text(v)) for k, v in value.items())
    return str(value)


def _items(value):
    """Coerce any value to a list of entries (dicts kept as dicts)."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [v for v in value if v is not None and _text(v) != ""]
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [value]


def _escape(text):
    return _text(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _split_first(text, separators=(":",)):
    """Split at the first separator, returning (head, tail)."""
    raw = _text(text)
    best = None
    for sep in separators:
        idx = raw.find(sep)
        if idx > 0 and (best is None or idx < best[0]):
            best = (idx, sep)
    if best is None:
        return "", raw
    idx, sep = best
    return raw[:idx].strip(), raw[idx + len(sep):].strip()


def _slug(text, limit=28):
    out = re.sub(r"[^A-Za-z0-9]+", "-", _text(text)).strip("-").upper()
    if len(out) > limit:
        out = out[:limit].rsplit("-", 1)[0]
    return out or "PROJECT"


class _Styles(object):
    """Paragraph styles for every element of the document."""

    def __init__(self):
        self.cover_kicker = ParagraphStyle("ck", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=_ACCENT, spaceAfter=6)
        self.cover_title = ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=32, leading=36, textColor=_NAVY, spaceAfter=6)
        self.cover_title_small = ParagraphStyle("cts", fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=_NAVY, spaceAfter=6)
        self.cover_sub = ParagraphStyle("cs", fontName="Helvetica", fontSize=13, leading=17, textColor=colors.HexColor("#44506B"), spaceAfter=18)
        self.h1 = ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=_NAVY, spaceBefore=0, spaceAfter=8)
        self.h1_plain = ParagraphStyle("H1P", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=_NAVY, spaceBefore=0, spaceAfter=8)
        self.h2 = ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=_ACCENT, spaceBefore=2, spaceAfter=6)
        self.h3 = ParagraphStyle("H3", fontName="Helvetica-Bold", fontSize=8.8, leading=11, textColor=_NAVY, spaceBefore=7, spaceAfter=3)
        self.body = ParagraphStyle("B", fontName="Helvetica", fontSize=8.6, leading=11.6, alignment=TA_JUSTIFY, textColor=_TEXT)
        self.small = ParagraphStyle("S", fontName="Helvetica", fontSize=7.9, leading=10.4, textColor=_TEXT)
        self.cell = ParagraphStyle("C", fontName="Helvetica", fontSize=7.9, leading=10.2, textColor=_TEXT)
        self.cellb = ParagraphStyle("CB", fontName="Helvetica-Bold", fontSize=7.9, leading=10.2, textColor=_TEXT)
        self.bullet = ParagraphStyle("BL", parent=self.body, leftIndent=11, bulletIndent=2, spaceAfter=1.5)
        self.toc1 = ParagraphStyle("TOC1", fontName="Helvetica-Bold", fontSize=9.2, leading=13, textColor=_NAVY, spaceBefore=4)
        self.toc2 = ParagraphStyle("TOC2", fontName="Helvetica", fontSize=8.4, leading=11, leftIndent=12, textColor=_TEXT)


class _Doc(BaseDocTemplate):
    def __init__(self, path, title, styles):
        BaseDocTemplate.__init__(self, path, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                                 topMargin=1.7 * cm, bottomMargin=1.6 * cm, title=title,
                                 author="Blueprint", subject="Software Requirements Specification")
        self.styles = styles
        self.doc_title = title
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body")
        self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._footer)])

    def _footer(self, canv, doc):
        canv.saveState()
        canv.setStrokeColor(_GRID)
        canv.setLineWidth(0.6)
        y = 1.15 * cm
        canv.line(1.8 * cm, y + 0.28 * cm, A4[0] - 1.8 * cm, y + 0.28 * cm)
        canv.setFont("Helvetica", 7.4)
        canv.setFillColor(_MUTED)
        left = _text(self.doc_title)[:110]
        canv.drawString(1.8 * cm, y, left)
        canv.drawRightString(A4[0] - 1.8 * cm, y, "Page %d" % doc.page)
        canv.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph):
            name = flowable.style.name
            if name == "H1":
                self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))
            elif name == "H2":
                self.notify("TOCEntry", (1, flowable.getPlainText(), self.page))


# ----------------------------------------------------------------- tables
def _grid(rows, widths, header=None, bold_first=False, styles=None):
    data = []
    if header:
        data.append([Paragraph(_escape(h), styles.cellb) for h in header])
    for row in rows:
        cells = []
        for i, value in enumerate(row):
            bold = bold_first and i == 0 and not header
            cells.append(Paragraph(_escape(value), styles.cellb if bold else styles.cell))
        data.append(cells)
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    commands = [("GRID", (0, 0), (-1, -1), 0.4, _GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6)]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), _HEAD_BG))
    elif bold_first:
        commands.append(("BACKGROUND", (0, 0), (0, -1), _LIGHT))
    table.setStyle(TableStyle(commands))
    return table


def _kv_rows(value):
    """Page information: string, dict, list of pairs, or list of strings."""
    if isinstance(value, dict):
        return [(_text(k), _text(v)) for k, v in value.items()]
    if isinstance(value, (list, tuple)):
        rows = []
        for entry in value:
            if isinstance(entry, dict):
                rows.append((_text(entry.get("label", "")), _text(entry.get("value", ""))))
            elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
                rows.append((_text(entry[0]), _text(entry[1])))
            else:
                head, tail = _split_first(entry)
                rows.append((head, tail) if head else ("Description", _text(entry)))
        return rows
    text = _text(value)
    if not text:
        return []
    return [("Page information", text)]


def _button_rows(value):
    rows = []
    for entry in _items(value):
        if isinstance(entry, dict):
            rows.append((_text(entry.get("label") or entry.get("name") or entry.get("button")),
                         _text(entry.get("action") or entry.get("description"))))
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            rows.append((_text(entry[0]), _text(entry[1])))
        else:
            head, tail = _split_first(entry)
            rows.append((head, tail) if head else (_text(entry), ""))
    return rows


_FIELD_STOP = re.compile(r"\b(must|shall|should|may|can|cannot|can not|is|are|has to|have to)\b", re.I)


def _guess_field(text):
    """Pull a field name out of a rule sentence when the model gave no field key."""
    raw = _text(text)
    match = _FIELD_STOP.search(raw)
    if not match or match.start() < 3:
        return ""
    head = re.sub(r"^(the|a|an)\s+", "", raw[:match.start()].strip(" ,.;:-"), flags=re.I)
    return head if 2 < len(head) <= 60 else ""


def _validation_rows(value):
    rows = []
    for entry in _items(value):
        if isinstance(entry, dict):
            field = _text(entry.get("field") or entry.get("name"))
            rule = _text(entry.get("rule") or entry.get("validation") or entry.get("text"))
            message = _text(entry.get("message") or entry.get("error"))
            rows.append((field, rule, message))
        elif isinstance(entry, (list, tuple)):
            cells = [_text(c) for c in entry] + ["", "", ""]
            rows.append((cells[0], cells[1], cells[2]))
        else:
            head, tail = _split_first(entry)
            if head and tail:
                field = _guess_field(head)
                if field and head.startswith(field):
                    rest = head[len(field):].lstrip(" ,.;:-")
                    rows.append((field, (rest + ": " + tail).strip(": ") if rest else tail, ""))
                else:
                    rows.append((head, tail, ""))
            else:
                rule = _text(entry)
                rows.append((_guess_field(rule), rule, ""))
    return rows


def _coded_rows(value):
    rows = []
    for entry in _items(value):
        if isinstance(entry, dict):
            rows.append((_text(entry.get("id") or entry.get("code")), _text(entry.get("text") or entry.get("rule"))))
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            rows.append((_text(entry[0]), _text(entry[1])))
        else:
            head, tail = _split_first(entry)
            rows.append((head, tail) if head else ("", _text(entry)))
    return rows


def _api_rows(value):
    rows = []
    for entry in _items(value):
        if isinstance(entry, dict):
            method = _text(entry.get("method"))
            path = _text(entry.get("endpoint") or entry.get("path"))
            rows.append((method, path, _text(entry.get("purpose") or entry.get("description"))))
            continue
        raw = _text(entry)
        method, rest = "", raw
        first = raw.split(" ", 1)
        if len(first) == 2 and first[0].upper() in _HTTP_METHODS:
            method, rest = first[0].upper(), first[1]
        endpoint, purpose = rest, ""
        if " - " in rest:
            endpoint, purpose = rest.split(" - ", 1)
        elif ": " in rest:
            endpoint, purpose = rest.split(": ", 1)
        rows.append((method, endpoint.strip(), purpose.strip()))
    return rows


def _pair_rows(value):
    rows = []
    for entry in _items(value):
        if isinstance(entry, dict):
            rows.append((_text(entry.get("name") or entry.get("entity") or entry.get("condition")),
                         _text(entry.get("fields") or entry.get("detail") or entry.get("message"))))
        else:
            head, tail = _split_first(entry, (":", " -> ", "->"))
            rows.append((head, tail) if head else ("", _text(entry)))
    return rows


# ------------------------------------------------- document-level sections
_NFR_ORDER = ["Performance", "Security", "Reliability", "Usability",
              "Compatibility", "Maintainability", "Scalability", "Accessibility"]


def _nfr_groups(value):
    """(category, [(id, text)]) in category order, for the grouped tables."""
    groups, order = {}, []
    for entry in _items(value):
        if isinstance(entry, dict):
            code = _text(entry.get("id") or entry.get("code"))
            text = _text(entry.get("text") or entry.get("requirement"))
            category = _text(entry.get("category")) or "General"
        else:
            code, text = _split_first(entry)
            category = "General"
        if not text:
            continue
        if category not in groups:
            groups[category] = []
            order.append(category)
        groups[category].append((code, text))
    order.sort(key=lambda c: (_NFR_ORDER.index(c) if c in _NFR_ORDER
                              else len(_NFR_ORDER), c))
    return [(category, groups[category]) for category in order]


def _bullets_or_note(value, styles, note):
    entries = _items(value)
    if not entries:
        return [Paragraph(_escape(note), styles.small)] if note else []
    return [Paragraph(_escape(entry), styles.bullet, bulletText="\u2022")
            for entry in entries]


def _data_model_flow(doc, styles, width):
    model = doc.get("data_model") if isinstance(doc.get("data_model"), dict) else {}
    entities = [e for e in _items(model.get("entities")) if isinstance(e, dict)]
    if not entities:
        return None
    flow = [Paragraph(_escape(
        "Every entity the page Database sections name, consolidated in one place. The "
        "source column says which page named it."), styles.body), Spacer(1, 5)]
    summary = _items(model.get("erd_summary"))
    if summary:
        flow.append(Paragraph("ERD summary", styles.h3))
        flow.extend(_bullets_or_note(summary, styles, ""))
        flow.append(Spacer(1, 5))
    flow.append(Paragraph("Entities and fields", styles.h3))
    flow.append(_grid(
        [(_text(e.get("name")), _text(e.get("fields")), _text(e.get("relationships")),
          _sources_cell(e.get("sources"))) for e in entities],
        [3.0 * cm, 5.4 * cm, 4.6 * cm, width - 13.0 * cm],
        header=["Entity", "Key fields", "Relationships", "Used in"], styles=styles))
    return flow


def _architecture_flow(value, styles, width):
    arch = value if isinstance(value, dict) else {}
    flow = []
    overview = _text(arch.get("overview"))
    if overview:
        flow += [Paragraph(_escape(overview), styles.body), Spacer(1, 5)]
    components = [c for c in _items(arch.get("components")) if isinstance(c, dict)]
    if components:
        flow.append(Paragraph("Components", styles.h3))
        flow.append(_grid([(_text(c.get("name")), _text(c.get("responsibility")))
                           for c in components],
                          [4.6 * cm, width - 4.6 * cm],
                          header=["Component", "Responsibility"], styles=styles))
        flow.append(Spacer(1, 5))
    if _items(arch.get("storage")):
        flow.append(Paragraph("Storage model", styles.h3))
        flow.extend(_bullets_or_note(arch.get("storage"), styles, ""))
        flow.append(Spacer(1, 5))
    if _items(arch.get("deployment")):
        flow.append(Paragraph("Deployment", styles.h3))
        flow.extend(_bullets_or_note(arch.get("deployment"), styles, ""))
    return flow or None


def _sources_cell(value, limit=3):
    """The pages that named an entity, capped so the column stays readable."""
    items = _items(value)
    if len(items) <= limit:
        return _text(items)
    return "; ".join(items[:limit]) + " (+%d more)" % (len(items) - limit)


def _trace_rows(value):
    rows = []
    for entry in _items(value):
        if not isinstance(entry, dict):
            continue
        criteria = _text(entry.get("acceptance") or entry.get("criteria"))
        if entry.get("basis") == "page" and criteria:
            page_name = _text(entry.get("page"))
            criteria = ("(page-level) see the acceptance criteria on %s" % page_name) if page_name else "(page-level) see the acceptance criteria on its page"
        rows.append((_text(entry.get("requirement")), _text(entry.get("module")),
                     _text(entry.get("page")),
                     criteria or "No acceptance criterion on this page"))
    return rows


def _document_sections(doc, styles, width):
    """(title, flow) for each document-level section that has content."""
    sections = []

    nfrs = _items(doc.get("non_functional_requirements"))
    if nfrs:
        flow = [Paragraph(_escape(
            "Requirements that apply to the product as a whole rather than to one page, "
            "grouped by category. Each one states a bound a tester can check."),
            styles.body), Spacer(1, 5)]
        for category, rows in _nfr_groups(nfrs):
            flow.append(Paragraph(_escape(category), styles.h3))
            flow.append(_grid(rows, [2.0 * cm, width - 2.0 * cm],
                              header=["ID", "Requirement"], styles=styles))
            flow.append(Spacer(1, 4))
        sections.append(("Non-Functional Requirements", flow))

    data_model = _data_model_flow(doc, styles, width)
    if data_model:
        sections.append(("Data Model", data_model))

    glossary = [g for g in _items(doc.get("glossary")) if isinstance(g, dict)]
    if glossary:
        flow = [Paragraph(_escape(
            "The domain and technical terms this specification uses, so a reader who "
            "was not in the meetings can follow it."), styles.body), Spacer(1, 5)]
        flow.append(_grid([(_text(g.get("term")), _text(g.get("definition")))
                           for g in glossary],
                          [4.2 * cm, width - 4.2 * cm],
                          header=["Term", "Definition"], styles=styles))
        sections.append(("Glossary", flow))

    assumptions = _items(doc.get("assumptions"))
    constraints = _items(doc.get("constraints"))
    if assumptions or constraints:
        flow = [Paragraph("Assumptions", styles.h3)]
        flow.extend(_bullets_or_note(assumptions, styles,
                                     "No assumption was recorded for this document."))
        flow += [Spacer(1, 6), Paragraph("Constraints", styles.h3)]
        flow.extend(_bullets_or_note(constraints, styles,
                                     "No constraint was recorded for this document."))
        sections.append(("Assumptions and Constraints", flow))

    interfaces = [i for i in _items(doc.get("external_interfaces")) if isinstance(i, dict)]
    if interfaces:
        flow = [Paragraph(_escape(
            "What this product talks to, and what crosses the boundary in each "
            "direction."), styles.body), Spacer(1, 5)]
        flow.append(_grid([(_text(i.get("name")), _text(i.get("type")), _text(i.get("detail")))
                           for i in interfaces],
                          [4.4 * cm, 3.4 * cm, width - 7.8 * cm],
                          header=["Interface", "Type", "What crosses it"], styles=styles))
        sections.append(("External Interfaces", flow))

    architecture = _architecture_flow(doc.get("architecture"), styles, width)
    if architecture:
        sections.append(("Architecture and Deployment", architecture))

    return sections


# ----------------------------------------------------------------- blocks
def _heading(number, title, styles):
    return Paragraph(_escape("%d. %s" % (number, title)), styles.h3)


def _bullets(value, styles):
    return [Paragraph(_escape(e), styles.bullet, bulletText="\u2022") for e in _items(value)]


def _paragraphs(value, styles):
    out = []
    for entry in _items(value):
        out += [Paragraph(_escape(entry), styles.small), Spacer(1, 1.5)]
    return out


def _page_block(page, number, styles, width):
    flow = [Paragraph(_escape("%s %s" % (number, _text(page.get("name")))), styles.h2)]

    flow.append(_heading(1, _SECTIONS[0], styles))
    info = _kv_rows(page.get("page_info"))
    if info:
        flow.append(_grid(info, [3.4 * cm, width - 3.4 * cm], styles=styles, bold_first=True))

    flow.append(_heading(2, _SECTIONS[1], styles))
    purpose = _text(page.get("purpose"))
    if purpose:
        flow.append(Paragraph(_escape(purpose), styles.body))

    flow.append(_heading(3, _SECTIONS[2], styles))
    flow.extend(_bullets(page.get("ui_components"), styles))

    flow.append(_heading(4, _SECTIONS[3], styles))
    buttons = _button_rows(page.get("buttons"))
    if buttons:
        flow.append(_grid(buttons, [4.3 * cm, width - 4.3 * cm], header=["Button", "Action"], styles=styles))

    flow.append(_heading(5, _SECTIONS[4], styles))
    validations = _validation_rows(page.get("validations"))
    if validations:
        three = any(row[2] for row in validations)
        if three:
            flow.append(_grid(validations, [3.4 * cm, 7.4 * cm, width - 10.8 * cm],
                              header=["Field", "Rule", "Message"], styles=styles))
        else:
            flow.append(_grid([(row[0], row[1]) for row in validations],
                              [3.4 * cm, width - 3.4 * cm], header=["Field", "Rule"], styles=styles))

    flow.append(_heading(6, _SECTIONS[5], styles))
    requirements = _coded_rows(page.get("functional_requirements"))
    if requirements:
        flow.append(_grid(requirements, [2.6 * cm, width - 2.6 * cm], header=["ID", "Requirement"], styles=styles))

    flow.append(_heading(7, _SECTIONS[6], styles))
    flow.extend(_paragraphs(page.get("user_flow"), styles))

    flow.append(_heading(8, _SECTIONS[7], styles))
    rules = _coded_rows(page.get("business_rules"))
    if rules:
        flow.append(_grid(rules, [2.6 * cm, width - 2.6 * cm], header=["ID", "Rule"], styles=styles))

    flow.append(_heading(9, _SECTIONS[8], styles))
    apis = _api_rows(page.get("api_requirements"))
    if apis:
        if any(row[0] for row in apis):
            flow.append(_grid(apis, [1.6 * cm, 6.5 * cm, width - 8.1 * cm],
                              header=["Method", "Endpoint", "Purpose"], styles=styles))
        else:
            flow.append(_grid([(row[1], row[2]) for row in apis], [6.8 * cm, width - 6.8 * cm],
                              header=["Endpoint", "Purpose"], styles=styles))

    flow.append(_heading(10, _SECTIONS[9], styles))
    database = _pair_rows(page.get("database"))
    if database:
        flow.append(_grid(database, [3.2 * cm, width - 3.2 * cm], header=["Entity", "Key fields"], styles=styles))

    flow.append(_heading(11, _SECTIONS[10], styles))
    errors = _pair_rows(page.get("error_messages"))
    if errors:
        flow.append(_grid(errors, [5.6 * cm, width - 5.6 * cm], header=["Condition", "Message"], styles=styles))

    flow.append(_heading(12, _SECTIONS[11], styles))
    flow.extend(_bullets(page.get("success_message"), styles))

    flow.append(_heading(13, _SECTIONS[12], styles))
    flow.extend(_bullets(page.get("acceptance_criteria"), styles))

    flow.append(_heading(14, _SECTIONS[13], styles))
    flow.extend(_bullets(page.get("notes"), styles))

    flow.append(PageBreak())
    return flow


def _doc_control(doc, title):
    today = datetime.date.today()
    date_text = "%d %s %d" % (today.day, _MONTHS[today.month - 1], today.year)
    rows = doc.get("document_control")
    if isinstance(rows, dict):
        return [(_text(k), _text(v)) for k, v in rows.items()]
    if isinstance(rows, (list, tuple)) and rows:
        out = []
        for entry in rows:
            if isinstance(entry, dict):
                out.append((_text(entry.get("label")), _text(entry.get("value"))))
            elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
                out.append((_text(entry[0]), _text(entry[1])))
        if out:
            return out
    return [
        ("Document ID", _text(doc.get("document_id")) or "SRS-%s" % _slug(title)),
        ("Version", _text(doc.get("version")) or "1.0"),
        ("Status", _text(doc.get("status")) or "Issued for review"),
        ("Date", _text(doc.get("date")) or date_text),
        ("Product", title),
        ("Prepared by", _text(doc.get("prepared_by")) or "Project team"),
        ("Organisation", _text(doc.get("organisation")) or ""),
        ("Intended audience", _text(doc.get("audience")) or "Project team, academic supervisor, department"),
        ("Classification", _text(doc.get("classification")) or "Internal"),
        ("Change record", _text(doc.get("change_record")) or "1.0 - first issue"),
    ]


def _story(doc, styles, width):
    title = _text(doc.get("project_title")) or "Software Requirements Specification"
    modules = [m for m in _items(doc.get("modules")) if isinstance(m, dict)]
    flow = []

    flow.append(Spacer(1, 1.2 * cm))
    flow.append(Paragraph(_escape(_text(doc.get("kicker")) or "SOFTWARE REQUIREMENTS SPECIFICATION"),
                          styles.cover_kicker))
    title_style = styles.cover_title if len(title) <= 42 else styles.cover_title_small
    flow.append(Paragraph(_escape(title), title_style))
    subtitle = _text(doc.get("subtitle"))
    if subtitle:
        flow.append(Paragraph(_escape(subtitle), styles.cover_sub))
    else:
        flow.append(Spacer(1, 0.2 * cm))
    abstract = _text(doc.get("abstract"))
    if abstract:
        flow.append(Paragraph(_escape(abstract), styles.body))
        flow.append(Spacer(1, 0.5 * cm))
    flow.append(_grid(_doc_control(doc, title), [3.6 * cm, width - 3.6 * cm],
                      header=["Field", "Value"], styles=styles))
    flow.append(PageBreak())

    flow.append(Paragraph("Contents", styles.h1_plain))
    toc = TableOfContents()
    toc.levelStyles = [styles.toc1, styles.toc2]
    toc.dotsMinLevel = 0
    flow.append(toc)
    flow.append(PageBreak())

    total_pages = sum(len(_items(m.get("pages"))) for m in modules)
    flow.append(Paragraph("1. Introduction", styles.h1))
    flow.append(Paragraph(_escape(
        "This document specifies the software requirements for %s. It is organised as %d module(s) and %d page "
        "block(s). Every page block carries the same fourteen sections in the same order: Page Information, "
        "Purpose, UI Components, Buttons, Validations, Functional Requirements, User Flow, Business Rules, "
        "API Requirements, Database, Error Messages, Success Message, Acceptance Criteria and Notes. Functional "
        "requirements are coded FR-<MODULE>-nn and business rules BR-<MODULE>-nn, so a requirement can be traced "
        "to the page and the rule that constrains it." % (title, len(modules), total_pages)), styles.body))
    flow.append(Spacer(1, 6))

    overview = doc.get("overview")
    if overview:
        for entry in _items(overview):
            flow.append(Paragraph(_escape(entry), styles.body))
            flow.append(Spacer(1, 4))

    notes = _items(doc.get("document_notes"))
    if notes:
        flow.append(Paragraph("Notes on this document", styles.h3))
        flow.extend(_bullets_or_note(notes, styles, ""))
    flow.append(PageBreak())

    number = 2
    for section_title, section_flow in _document_sections(doc, styles, width):
        flow.append(Paragraph(_escape("%d. %s" % (number, section_title)), styles.h1))
        flow.extend(section_flow)
        flow.append(PageBreak())
        number += 1

    flow.append(Paragraph(_escape("%d. Modules and Pages" % number), styles.h1))
    number += 1
    rows = []
    for index, module in enumerate(modules, start=1):
        rows.append((str(index), _text(module.get("name")), str(len(_items(module.get("pages"))))))
    if rows:
        flow.append(_grid(rows, [1.3 * cm, width - 3.5 * cm, 2.2 * cm],
                          header=["No.", "Module", "Pages"], styles=styles))
    flow.append(PageBreak())

    for module_index, module in enumerate(modules, start=1):
        name = _text(module.get("name")) or "Module %02d" % module_index
        flow.append(Paragraph(_escape(name), styles.h1))
        intro = _text(module.get("intro")) or _text(module.get("description"))
        if intro:
            flow.append(Paragraph(_escape(intro), styles.body))
            flow.append(Spacer(1, 4))
        pages = [p for p in _items(module.get("pages")) if isinstance(p, dict)]
        if pages:
            flow.append(Spacer(1, 6))
            flow.append(_grid([(_text(p.get("name")),) for p in pages], [width],
                              header=["Pages in this module"], styles=styles))
        flow.append(PageBreak())
        for page_index, page in enumerate(pages, start=1):
            flow.extend(_page_block(page, "%d.%d" % (module_index, page_index), styles, width))

    trace = _trace_rows(doc.get("traceability"))
    if trace:
        flow.append(Paragraph(_escape("%d. Requirements Traceability Matrix" % number), styles.h1))
        number += 1
        flow.append(Paragraph(_escape(
            "Every functional requirement with the module and page that carry it and the "
            "acceptance criteria that prove it, so a reader can trace a requirement to its "
            "test. A row that reads (page-level) is proved by the criteria of its page; a "
            "row that reads No acceptance criterion on this page has nothing in the "
            "document that proves it yet."), styles.body))
        flow.append(Spacer(1, 6))
        flow.append(_grid(trace, [2.2 * cm, 3.1 * cm, 3.5 * cm, width - 8.8 * cm],
                          header=["ID", "Module", "Page", "Acceptance criteria"],
                          styles=styles))
        flow.append(PageBreak())

    issues = _coded_rows(doc.get("open_issues"))
    if issues:
        flow.append(Paragraph("Appendix A - Open Issues", styles.h1))
        flow.append(Paragraph(_escape(
            "Each item is a decision the source material does not make. No requirement in this document "
            "invents an answer."), styles.body))
        flow.append(Spacer(1, 6))
        flow.append(_grid(issues, [1.7 * cm, width - 1.7 * cm], header=["ID", "Open issue"], styles=styles))

    return flow


def render_srs_pdf(doc, out_path):
    """Render the specification described by ``doc`` to ``out_path``.

    Missing keys are treated as empty; a page with an empty list keeps the
    section heading and prints no body. Returns ``out_path``.
    """
    doc = doc or {}
    styles = _Styles()
    title = _text(doc.get("project_title")) or "Software Requirements Specification"
    template = _Doc(out_path, "%s - Software Requirements Specification" % title, styles)
    width = template.width
    template.multiBuild(_story(doc, styles, width))
    return out_path
