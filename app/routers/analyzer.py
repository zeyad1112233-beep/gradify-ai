import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectAnalysis, SRSDocument
from app.schemas import AnalysisOut, AnalysisUpdate
from app.services.analyzer import analyze_with_llm

router = APIRouter(prefix="/api/v1/projects", tags=["AI Analyzer"])


@router.post("/{project_id}/analyze", response_model=AnalysisOut, status_code=201)
def analyze_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    srs = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == project_id)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    if not srs or not srs.extracted_text:
        raise HTTPException(status_code=400, detail="Upload an SRS first")

    result = analyze_with_llm(srs.extracted_text)
    analysis = ProjectAnalysis(
        project_id=project_id,
        srs_id=srs.id,
        summary=result["summary"],
        requirements=json.dumps(result["requirements"]),
        overview=result.get("overview") or None,
        objectives=json.dumps(result.get("objectives") or []),
        scope=json.dumps(result.get("scope") or []),
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    return AnalysisOut(
        id=analysis.id,
        project_id=analysis.project_id,
        srs_id=analysis.srs_id,
        summary=analysis.summary,
        overview=analysis.overview,
        objectives=json.loads(analysis.objectives or "[]"),
        scope=json.loads(analysis.scope or "[]"),
        requirements=result["requirements"],
        created_at=analysis.created_at,
    )

@router.patch("/{project_id}/analysis", response_model=AnalysisOut)
def edit_analysis(project_id: int, body: AnalysisUpdate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .order_by(ProjectAnalysis.id.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=404, detail="Run analyze first")

    if body.summary is not None:
        analysis.summary = body.summary.strip()
    if body.requirements is not None:
        cleaned = [r.strip() for r in body.requirements if r.strip()]
        if not cleaned:
            raise HTTPException(status_code=400, detail="Requirements cannot be empty")
        analysis.requirements = json.dumps(cleaned)
    db.commit()
    db.refresh(analysis)

    return AnalysisOut(
        id=analysis.id,
        project_id=analysis.project_id,
        srs_id=analysis.srs_id,
        summary=analysis.summary,
        overview=analysis.overview,
        objectives=json.loads(analysis.objectives or "[]"),
        scope=json.loads(analysis.scope or "[]"),
        requirements=json.loads(analysis.requirements or "[]"),
        created_at=analysis.created_at,
    )