import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectAnalysis, ProjectModule
from app.schemas import ModuleOut
from app.services.modules import generate_modules

router = APIRouter(prefix="/api/v1/projects", tags=["AI Modules"])


@router.post("/{project_id}/modules/generate", response_model=list[ModuleOut], status_code=201)
def generate_project_modules(project_id: int, db: Session = Depends(get_db)):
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
        raise HTTPException(status_code=400, detail="Run analyze first")

    items = generate_modules(json.loads(analysis.requirements))
    saved = []
    for item in items:
        module = ProjectModule(
            project_id=project_id,
            analysis_id=analysis.id,
            name=item["name"],
            description=item["description"],
        )
        db.add(module)
        saved.append(module)
    db.commit()
    for module in saved:
        db.refresh(module)

    return [ModuleOut(id=m.id, name=m.name, description=m.description) for m in saved]