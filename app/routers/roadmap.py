
import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask
from app.schemas import RoadmapOut
from app.services.roadmap import build_roadmap, enrich

router = APIRouter(prefix="/api/v1/projects", tags=["Roadmap"])


@router.get("/{project_id}/roadmap", response_model=RoadmapOut)
def get_roadmap(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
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
    data = enrich(build_roadmap(tasks), start_date)

    warning = None
    if deadline and data["finish_date"] and data["finish_date"] > deadline:
        late = (data["finish_date"] - deadline).days
        warning = f"Project finishes {late} days after the deadline"
    data["warning"] = warning
    return data