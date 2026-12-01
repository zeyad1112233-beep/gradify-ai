
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectAnalysis, ProjectModule, ProjectTask
from app.schemas import ModuleCreate, ModuleOut, ModuleUpdate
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

PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}


def get_module_or_404(project_id: int, module_id: int, db: Session) -> ProjectModule:
    get_project_or_404(project_id, db)
    module = (
        db.query(ProjectModule)
        .filter(ProjectModule.id == module_id, ProjectModule.project_id == project_id)
        .first()
    )
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")
    return module


def ensure_unique_name(db: Session, project_id: int, name: str, exclude_id: int | None = None):
    query = db.query(ProjectModule).filter(
        ProjectModule.project_id == project_id,
        ProjectModule.status != "Rejected",
    )
    for m in query.all():
        if m.id != exclude_id and m.name.strip().lower() == name.strip().lower():
            raise HTTPException(status_code=409, detail="Module name already exists")


def clean_priority(value: str) -> str:
    result = PRIORITIES.get(value.strip().lower())
    if not result:
        raise HTTPException(status_code=400, detail="Priority must be High, Medium or Low")
    return result


@router.post("/{project_id}/modules", response_model=ModuleOut, status_code=201)
def add_module(project_id: int, body: ModuleCreate, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    ensure_unique_name(db, project_id, name)

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .order_by(ProjectAnalysis.id.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=400, detail="Run analyze first")

    module = ProjectModule(
        project_id=project_id,
        analysis_id=analysis.id,
        name=name,
        description=body.description,
        priority=clean_priority(body.priority),
        requirement_mapping="[]",
        depends_on="[]",
        status="Accepted",
        reasoning="Added manually",
    )
    db.add(module)
    db.commit()
    db.refresh(module)
    return to_out(module)


@router.patch("/{project_id}/modules/{module_id}", response_model=ModuleOut)
def edit_module(project_id: int, module_id: int, body: ModuleUpdate, db: Session = Depends(get_db)):
    module = get_module_or_404(project_id, module_id, db)

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        ensure_unique_name(db, project_id, name, exclude_id=module.id)
        module.name = name
    if body.description is not None:
        module.description = body.description
    if body.priority is not None:
        module.priority = clean_priority(body.priority)

    if module.status == "AI-Generated":
        module.status = "Edited"
    db.commit()
    db.refresh(module)
    return to_out(module)


@router.post("/{project_id}/modules/{module_id}/accept", response_model=ModuleOut)
def accept_module(project_id: int, module_id: int, db: Session = Depends(get_db)):
    module = get_module_or_404(project_id, module_id, db)
    module.status = "Accepted"
    db.commit()
    db.refresh(module)
    return to_out(module)


@router.post("/{project_id}/modules/{module_id}/reject", response_model=ModuleOut)
def reject_module(project_id: int, module_id: int, db: Session = Depends(get_db)):
    module = get_module_or_404(project_id, module_id, db)
    module.status = "Rejected"
    db.commit()
    db.refresh(module)
    return to_out(module)


@router.delete("/{project_id}/modules/{module_id}", status_code=204)
def delete_module(project_id: int, module_id: int, db: Session = Depends(get_db)):
    module = get_module_or_404(project_id, module_id, db)
    db.query(ProjectTask).filter(ProjectTask.module_id == module.id).delete(
        synchronize_session=False
    )
    db.delete(module)
    db.commit()