import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectModule, ProjectTask
from app.schemas import TaskOut
from app.services.tasks import generate_tasks

router = APIRouter(prefix="/api/v1/projects", tags=["AI Tasks"])


@router.post("/{project_id}/tasks/generate", response_model=list[TaskOut], status_code=201)
def generate_project_tasks(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    modules = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .filter(ProjectModule.status != "Rejected")
        .all()
    )
    if not modules:
        raise HTTPException(status_code=400, detail="Generate modules first")

    items = generate_tasks(
        [{"id": m.id, "name": m.name, "description": m.description} for m in modules]
    )
    if not items:
        raise HTTPException(status_code=502, detail="AI did not return tasks, try again")

    saved = []
    for item in items:
        task = ProjectTask(
            project_id=project_id,
            module_id=item["module_id"],
            title=item["title"],
            description=item["description"],
            estimate_hours=item["estimate_hours"],
            depends_on=json.dumps(item["depends_on"]),
        )
        db.add(task)
        saved.append((task, item["depends_on"]))
    db.commit()

    result = []
    for task, deps in saved:
        db.refresh(task)
        result.append(
            TaskOut(
                id=task.id,
                module_id=task.module_id,
                title=task.title,
                description=task.description,
                estimate_hours=task.estimate_hours,
                depends_on=deps,
            )
        )
    return result