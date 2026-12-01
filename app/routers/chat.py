import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectAnalysis, ProjectModule, ProjectTask, SRSDocument
from app.schemas import ChatIn, ChatOut
from app.services.analyzer import pick_module_text
from app.services.chat import answer_question

router = APIRouter(prefix="/api/v1/projects", tags=["Chat Assistant"])


@router.post("/{project_id}/chat", response_model=ChatOut)
def chat(project_id: int, body: ChatIn, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not body.question.strip():
        raise HTTPException(status_code=400, detail="Question is empty")

    parts = []

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .order_by(ProjectAnalysis.id.desc())
        .first()
    )
    if analysis:
        parts.append("SUMMARY: " + (analysis.summary or ""))
        reqs = json.loads(analysis.requirements or "[]")
        parts.append("REQUIREMENTS:\n" + "\n".join("- " + r for r in reqs))

    modules = db.query(ProjectModule).filter(ProjectModule.project_id == project_id).all()
    if modules:
        parts.append(
            "MODULES:\n"
            + "\n".join(f"- {m.name}: {m.description or ''}" for m in modules)
        )

    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if tasks:
        parts.append(
            "TASKS:\n"
            + "\n".join(
                f"- {t.title} (module {t.module_id}, {t.estimate_hours or 0}h, "
                f"depends on {t.depends_on or '[]'})"
                for t in tasks
            )
        )

    srs = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == project_id)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    if srs and srs.extracted_text:
        parts.append("SRS TEXT:\n" + pick_module_text(srs.extracted_text)[:12000])

    if not parts:
        raise HTTPException(status_code=400, detail="Upload an SRS first")

    answer = answer_question(body.question, "\n\n".join(parts))
    return ChatOut(answer=answer)