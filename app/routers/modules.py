
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectAnalysis, ProjectModule, ProjectTask
from app.schemas import ModuleOut
from app.services.modules import generate_modules

router = APIRouter(prefix="/api/v1/projects", tags=["AI Modules"])

def to_out(m: ProjectModule) -> ModuleOut:
    return ModuleOut(
        id=m.id,
        name=m.name,
        description=m.description,
        priority=m.priority or "Medium",
        status=m.status or "AI-Generated",
        requirements=json.loads(m.requirement_mapping or "[]"),
        depends_on=json.loads(m.depends_on or "[]"),
        reasoning=m.reasoning,
    )


def get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("/{project_id}/modules/generate", response_model=list[ModuleOut], status_code=201)
def generate_project_modules(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .order_by(ProjectAnalysis.id.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=400, detail="Run analyze first")

    items = generate_modules(json.loads(analysis.requirements))
    if not items:
        raise HTTPException(status_code=502, detail="AI did not return modules, try again")

    old = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .filter(ProjectModule.status == "AI-Generated")
        .all()
    )
    old_ids = [m.id for m in old]
    if old_ids:
        db.query(ProjectTask).filter(ProjectTask.module_id.in_(old_ids)).delete(
            synchronize_session=False
        )
        for m in old:
            db.delete(m)

    saved = []
    for item in items:
        module = ProjectModule(
            project_id=project_id,
            analysis_id=analysis.id,
            name=item["name"],
            description=item["description"],
            priority=item["priority"],
            requirement_mapping=json.dumps(item["requirements"]),
            depends_on=json.dumps(item["depends_on"]),
            status="AI-Generated",
            reasoning=item["reasoning"],
        )
        db.add(module)
        saved.append(module)
    db.commit()
    for module in saved:
        db.refresh(module)

    return [to_out(m) for m in saved]


@router.get("/{project_id}/modules", response_model=list[ModuleOut])
def list_project_modules(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    rows = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .order_by(ProjectModule.id)
        .all()
    )
    return [to_out(m) for m in rows]