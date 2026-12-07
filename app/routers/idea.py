"""Endpoints for turning a short idea into an SRS.

Two ways in:
  POST /api/v1/ideas                         -> creates the project AND the SRS
  POST /api/v1/projects/{id}/generate-srs    -> generates an SRS for an existing project

Both store the generated text in SRSDocument.extracted_text with status
"GENERATED", so /analyze, modules and tasks work exactly as they do for an
uploaded file. No new tables, no migration.

Paths are written in full (no router prefix) on purpose: a short path like
/api/v1/projects/from-idea would be captured by GET /api/v1/projects/{project_id}
and answered with 405 Method Not Allowed.
"""

import json
import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, SRSDocument
from app.services.idea import idea_to_srs, normalize_roles, srs_to_text
from app.services.proposal import advance as proposal_advance, build_proposal, next_step as proposal_next_step
from app.services.srs_pdf import render_srs_pdf
from app.services.srs_writer import counts as srs_counts, generate_full_srs, pdf_document, render_srs


# ---------------------------------------------------------------------------
# BACKEND - not part of the AI discussion
# (FastAPI endpoints, database access, response shaping)
# ---------------------------------------------------------------------------


router = APIRouter(tags=["AI Idea"])


class IdeaIn(BaseModel):
    idea: str = Field(min_length=10, max_length=2000)
    team_size: int = Field(default=5, ge=1, le=50)
    roles: list[str] | None = None


class GeneratedSRSOut(BaseModel):
    project_id: int
    srs_id: int
    project_name: str
    summary: str
    requirements_count: int
    modules_count: int
    roles: list[str]
    assumptions: list[str]
    preview: str


def _save_srs(db: Session, project: Project, srs: dict) -> SRSDocument:
    text = srs_to_text(srs)
    doc = SRSDocument(
        project_id=project.id,
        file_name="generated-srs.txt",
        file_path="",
        file_size=len(text.encode("utf-8")),
        version="v1.0",
        status="GENERATED",
        uploaded_by="AI",
        extracted_text=text,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if not (project.title or "").strip() or project.title.strip().lower() in {"new project", "untitled"}:
        project.title = srs["project_name"]
        db.commit()

    return doc


def _out(project_id: int, doc: SRSDocument, srs: dict, roles: list[dict]) -> GeneratedSRSOut:
    return GeneratedSRSOut(
        project_id=project_id,
        srs_id=doc.id,
        project_name=srs["project_name"],
        summary=srs["summary"],
        requirements_count=len(srs["functional_requirements"]),
        modules_count=len(srs["modules"]),
        roles=[r["name"] for r in roles],
        assumptions=srs["assumptions"],
        preview=(doc.extracted_text or "")[:1200],
    )


@router.post("/api/v1/ideas", response_model=GeneratedSRSOut, status_code=201)
def create_project_from_idea(body: IdeaIn, db: Session = Depends(get_db)):
    roles = normalize_roles(body.roles)
    try:
        srs = idea_to_srs(body.idea, body.team_size, roles)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    project = Project(
        title=srs["project_name"][:255],
        code=None,
        project_type="AI-Generated",
        status="Planning",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    project.team_roles = json.dumps(roles)
    db.commit()

    doc = _save_srs(db, project, srs)
    return _out(project.id, doc, srs, roles)


@router.post("/api/v1/projects/{project_id}/generate-srs", response_model=GeneratedSRSOut, status_code=201)
def generate_srs_from_idea(project_id: int, body: IdeaIn, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    roles = normalize_roles(body.roles)
    try:
        srs = idea_to_srs(body.idea, body.team_size, roles)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    project.team_roles = json.dumps(roles)
    db.commit()
    doc = _save_srs(db, project, srs)
    return _out(project_id, doc, srs, roles)


# ---------------------------------------------------------------------------
# Full SRS writer: an uploaded proposal becomes the same per-page SRS format
# the team writes by hand (modules, then 14 sections for every page).
# ---------------------------------------------------------------------------


class ProposalChatIn(BaseModel):
    message: str = Field(default="", max_length=4000)
    history: list[dict] | None = None
    title: str | None = None


class ProposalChatOut(BaseModel):
    done: bool
    field: str
    question: str
    proposal: str
    srs_id: int | None = None


class FullSRSOut(BaseModel):
    project_id: int
    srs_id: int
    modules_count: int
    pages_count: int
    requirements_count: int
    pdf_url: str
    preview: str


def _uploads_dir() -> str:
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(root, "uploads")
    os.makedirs(path, exist_ok=True)
    return path


@router.post(
    "/api/v1/projects/{project_id}/generate-full-srs",
    response_model=FullSRSOut,
    status_code=201,
)
def generate_full_srs_for_project(project_id: int, title: str | None = None,
                                  db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    source = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == project_id)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    if not source or not source.extracted_text:
        raise HTTPException(status_code=400, detail="Upload a proposal first")

    stored_roles = None
    if project.team_roles:
        try:
            stored_roles = json.loads(project.team_roles)
        except ValueError:
            stored_roles = None
    roles = normalize_roles(stored_roles)
    doc_title = (title or project.title or "").strip() or "Untitled Project"

    try:
        srs = generate_full_srs(source.extracted_text, doc_title, roles)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    text = render_srs(doc_title, srs["modules"], srs)
    doc = SRSDocument(
        project_id=project.id,
        file_name="generated-full-srs.txt",
        file_path="",
        file_size=len(text.encode("utf-8")),
        version="v1.0",
        status="GENERATED",
        uploaded_by="AI",
        extracted_text=text,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    pdf_doc = pdf_document(srs, doc_title)
    pdf_path = os.path.join(_uploads_dir(), "srs_%d.pdf" % doc.id)
    try:
        render_srs_pdf(pdf_doc, pdf_path)
        doc.file_path = pdf_path
        doc.file_size = os.path.getsize(pdf_path)
        db.commit()
    except Exception as exc:  # the text SRS is still valid without the PDF
        print("PDF RENDER ERROR:", repr(exc))
        pdf_path = ""

    totals = srs_counts(srs["modules"])
    return FullSRSOut(
        project_id=project_id,
        srs_id=doc.id,
        modules_count=totals["modules"],
        pages_count=totals["pages"],
        requirements_count=totals["requirements"],
        pdf_url=("/api/v1/projects/%d/srs/%d/pdf" % (project_id, doc.id)) if pdf_path else "",
        preview=text[:1200],
    )


@router.get("/api/v1/projects/{project_id}/srs/{srs_id}/pdf")
def download_srs_pdf(project_id: int, srs_id: int, db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")
    path = doc.file_path or ""
    if not os.path.basename(path).startswith("srs_") or not path.lower().endswith(".pdf"):
        raise HTTPException(status_code=404, detail="This SRS has no generated PDF")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="The PDF file is missing - run generate-full-srs again")
    return FileResponse(path, media_type="application/pdf", filename="srs_%d.pdf" % doc.id)


# ---------------------------------------------------------------------------
# Guided proposal writer: a short conversation becomes a proposal document,
# stored as a normal SRSDocument so generate-full-srs can read it next.
# ---------------------------------------------------------------------------


@router.post("/api/v1/projects/{project_id}/proposal/chat", response_model=ProposalChatOut)
def proposal_chat(project_id: int, data: ProposalChatIn, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    history = proposal_advance(project_id, data.message, data.history)
    if not history:
        raise HTTPException(status_code=400, detail="Send the first message first")

    step = proposal_next_step(history)
    if not step.get("done"):
        return ProposalChatOut(
            done=False,
            field=step.get("field") or "problem",
            question=step.get("question") or "",
            proposal="",
            srs_id=None,
        )

    try:
        text = build_proposal(history, data.title or project.title or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    doc = SRSDocument(
        project_id=project.id,
        file_name="proposal-from-chat.txt",
        file_path="",
        file_size=len(text.encode("utf-8")),
        version="v1.0",
        status="UPLOADED",
        uploaded_by="AI",
        extracted_text=text,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return ProposalChatOut(done=True, field="done", question="", proposal=text, srs_id=doc.id)

PAGE = """<!doctype html><meta charset=utf-8><title>Gradify</title>
<style>
body{font:16px system-ui;max-width:680px;margin:auto;padding:16px;background:#111;color:#eee}
p{margin:6px 0;padding:8px 10px;border-radius:8px;background:#1b1f27;white-space:pre-wrap}
.me{background:#26405c}
button{padding:8px 14px;border-radius:8px;border:0;background:#2f6feb;color:#fff;font-size:15px;cursor:pointer}
input{width:100%;padding:10px;margin-top:10px;border-radius:8px;border:0;font-size:15px}
a{color:#7fb2ff}
</style>
<div id=l></div><input id=m autofocus placeholder="اكتب هنا واضغط Enter">
<script>
var p = new URLSearchParams(location.search).get("p") || "2";
var l = document.getElementById("l"), m = document.getElementById("m");
function a(t, c) { var d = document.createElement("p"); if (c) d.className = c;
  d.textContent = t; l.append(d); d.scrollIntoView(); }
m.onkeydown = async function (e) {
  if (e.key != "Enter" || !m.value.trim()) return;
  var v = m.value.trim(); m.value = ""; a(v, "me");
  var r = await fetch("/api/v1/projects/" + p + "/proposal/chat",
    { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: v }) });
  var j = await r.json();
  if (!j.done) { a(j.question); return; }
  a("تم، دي المسودة:");
  a(j.proposal);
  var b = document.createElement("button");
  b.textContent = "اعمل SRS كامل";
  b.onclick = async function () {
    b.disabled = true; b.textContent = "بيبني...";
    var q = await fetch("/api/v1/projects/" + p + "/generate-full-srs", { method: "POST" });
    var x = await q.json();
    if (!q.ok) { a("مشكلة: " + (x.detail || q.status)); return; }
    a("خلص. " + x.modules_count + " موديول، " + x.pages_count + " صفحة، " + x.requirements_count + " متطلب");
    var link = document.createElement("a");
    link.href = x.pdf_url; link.target = "_blank"; link.textContent = "افتح الـ PDF";
    var d = document.createElement("p"); d.append(link); l.append(d);
  };
  l.append(b);
};
</script>"""


@router.get("/proposal", response_class=HTMLResponse)
def proposal_page():
    """A one-page chat so the six questions can be answered without Postman."""
    return HTMLResponse(PAGE)



@router.post("/api/v1/projects/{project_id}/build-all")
def build_all(project_id: int, title: str | None = None, db: Session = Depends(get_db)):
    """One call: proposal -> full SRS -> analysis -> modules -> tasks -> roadmap."""
    from app.routers.analyzer import analyze_project
    from app.routers.modules import generate_project_modules
    from app.routers.roadmap import generate_roadmap
    from app.routers.tasks import generate_project_tasks

    steps = {}
    current = "srs"
    try:
        srs_out = generate_full_srs_for_project(project_id, title=title, db=db)
        steps["srs"] = {
            "srs_id": srs_out.srs_id,
            "modules": srs_out.modules_count,
            "pages": srs_out.pages_count,
            "requirements": srs_out.requirements_count,
            "pdf_url": srs_out.pdf_url,
        }

        current = "analysis"
        analysis = analyze_project(project_id, db=db)
        steps["analysis"] = {"id": analysis.id, "requirements": len(analysis.requirements)}

        current = "modules"
        modules = generate_project_modules(project_id, db=db)
        steps["modules"] = [m.name for m in modules]

        current = "tasks"
        tasks = generate_project_tasks(project_id, db=db)
        steps["tasks"] = len(tasks)

        current = "roadmap"
        roadmap = generate_roadmap(project_id, db=db)
        steps["roadmap"] = {
            "roadmap_id": roadmap["roadmap_id"],
            "total_days": roadmap["total_days"],
            "milestones": len(roadmap["milestones"]),
            "conflicts": len(roadmap["conflicts"]),
        }
    except Exception as exc:
        detail = getattr(exc, "detail", None) or str(exc)
        raise HTTPException(status_code=500, detail="failed at %s: %s" % (current, detail))

    return {"project_id": project_id, "steps": steps}
