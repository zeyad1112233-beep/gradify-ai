import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectInsight, SRSDocument
from app.schemas import InsightEdit, InsightOut
from app.services.insights import KEYS, extract_insights

router = APIRouter(prefix="/api/v1/projects", tags=["AI Analyzer"])


def to_out(row: ProjectInsight) -> InsightOut:
    return InsightOut(
        id=row.id,
        created_at=row.created_at,
        **{k: json.loads(getattr(row, k) or "[]") for k in KEYS},
    )


def latest(db: Session, project_id: int):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return (
        db.query(ProjectInsight)
        .filter(ProjectInsight.project_id == project_id)
        .order_by(ProjectInsight.id.desc())
        .first()
    )


@router.post("/{project_id}/insights/generate", response_model=InsightOut, status_code=201)
def generate_insights(project_id: int, db: Session = Depends(get_db)):
    latest(db, project_id)
    srs = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == project_id)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    if not srs or not srs.extracted_text:
        raise HTTPException(status_code=400, detail="Upload an SRS first")

    data = extract_insights(srs.extracted_text)
    row = ProjectInsight(
        project_id=project_id, **{k: json.dumps(v) for k, v in data.items()}
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return to_out(row)


@router.get("/{project_id}/insights", response_model=InsightOut)
def get_insights(project_id: int, db: Session = Depends(get_db)):
    row = latest(db, project_id)
    if not row:
        raise HTTPException(status_code=404, detail="No insights yet")
    return to_out(row)


@router.patch("/{project_id}/insights", response_model=InsightOut)
def edit_insights(project_id: int, body: InsightEdit, db: Session = Depends(get_db)):
    row = latest(db, project_id)
    if not row:
        raise HTTPException(status_code=404, detail="No insights yet")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(row, k, json.dumps(v))
    db.commit()
    db.refresh(row)
    return to_out(row)