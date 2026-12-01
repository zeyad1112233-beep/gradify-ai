import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask
from app.schemas import RoadmapItemOut
from app.services.roadmap import build_roadmap

router = APIRouter(prefix="/api/v1/projects", tags=["Roadmap"])


@router.get("/{project_id}/roadmap", response_model=list[RoadmapItemOut])
def get_roadmap(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    rows = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    if not rows:
        raise HTTPException(status_code=400, detail="Generate tasks first")

    tasks = [
        {
            "task_id": r.id,
            "module_id": r.module_id,
            "title": r.title,
            "estimate_hours": r.estimate_hours or 0,
            "depends_on": json.loads(r.depends_on or "[]"),
        }
        for r in rows
    ]
    return [RoadmapItemOut(**item) for item in build_roadmap(tasks)]