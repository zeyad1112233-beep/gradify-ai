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

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, SRSDocument
from app.services.idea import idea_to_srs, normalize_roles, srs_to_text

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
