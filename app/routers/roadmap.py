import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask, RoadmapOverride
from app.schemas import RoadmapOut, RoadmapTaskUpdate
from app.services.roadmap import build_roadmap, enrich
from app.services.roadmap_pdf import build_roadmap_pdf

router = APIRouter(prefix="/api/v1/projects", tags=["Roadmap"])


def build_data(project_id: int, start_date, deadline, db: Session):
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

    overrides = {
        o.task_id: o
        for o in db.query(RoadmapOverride)
        .filter(RoadmapOverride.project_id == project_id)
        .all()
    }
    for item in data["items"]:
        o = overrides.get(item["task_id"])
        if not o:
            continue
        if o.start_date:
            item["start_date"] = date.fromisoformat(o.start_date)
        if o.end_date:
            item["end_date"] = date.fromisoformat(o.end_date)
        item["manual"] = True

    return project, data


@router.get("/{project_id}/roadmap", response_model=RoadmapOut)
def get_roadmap(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
    _, data = build_data(project_id, start_date or date.today(), deadline, db)
    return data


@router.patch("/{project_id}/roadmap/tasks/{task_id}")
def update_task_dates(
    project_id: int,
    task_id: int,
    payload: RoadmapTaskUpdate,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    task = (
        db.query(ProjectTask)
        .filter(ProjectTask.id == task_id, ProjectTask.project_id == project_id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    override = (
        db.query(RoadmapOverride)
        .filter(
            RoadmapOverride.project_id == project_id,
            RoadmapOverride.task_id == task_id,
        )
        .first()
    )
    if not override:
        override = RoadmapOverride(project_id=project_id, task_id=task_id)
        db.add(override)

    if payload.start_date:
        override.start_date = payload.start_date
    if payload.end_date:
        override.end_date = payload.end_date
    db.commit()
    db.refresh(override)

    return {
        "task_id": task_id,
        "start_date": override.start_date,
        "end_date": override.end_date,
        "manual": True,
    }


@router.delete("/{project_id}/roadmap/tasks/{task_id}")
def reset_task_dates(project_id: int, task_id: int, db: Session = Depends(get_db)):
    db.query(RoadmapOverride).filter(
        RoadmapOverride.project_id == project_id,
        RoadmapOverride.task_id == task_id,
    ).delete()
    db.commit()
    return {"task_id": task_id, "manual": False}


@router.get("/{project_id}/roadmap/export")
def export_roadmap(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
    project, data = build_data(project_id, start_date, deadline, db)
    name = getattr(project, "name", None) or getattr(project, "title", None) or f"Project {project_id}"
    pdf = build_roadmap_pdf(data, name)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="roadmap_project_{project_id}.pdf"'
        },
    )