import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask, RoadmapOverride
from app.schemas import RoadmapOut, RoadmapTaskUpdate
from app.services.roadmap import build_roadmap, enrich
from app.services.gantt_svg import build_gantt_svg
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
    roles = {t.id: (t.role or "Unassigned") for t in rows}
    data = enrich(level_by_role(build_roadmap(tasks), roles), start_date)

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


@router.get("/{project_id}/roadmap/saved")
def get_saved_roadmap(project_id: int, db: Session = Depends(get_db)):
    rm = db.query(_RM).filter(_RM.project_id == project_id).order_by(_RM.id.desc()).first()
    if not rm:
        raise HTTPException(status_code=404, detail="No roadmap generated yet")
    rows = db.query(_MS).filter(_MS.roadmap_id == rm.id).order_by(_MS.id).all()
    schedule = []
    try:
        _, data = build_data(
            project_id,
            rm.start_date.date() if rm.start_date else date.today(),
            rm.end_date.date() if rm.end_date else None,
            db,
        )
        schedule = [
            {
                "task_id": i.get("task_id"),
                "title": i.get("title"),
                "module_id": i.get("module_id"),
                "role": i.get("role"),
                "start_day": i.get("start_day"),
                "end_day": i.get("end_day"),
                "start_date": i.get("start_date"),
                "end_date": i.get("end_date"),
                "estimate_hours": i.get("estimate_hours"),
                "is_critical": i.get("is_critical"),
                "manual": i.get("manual", False),
            }
            for i in data.get("items", [])
        ]
    except HTTPException:
        schedule = []
    return {
        "roadmap_id": rm.id,
        "status": rm.status,
        "start_date": rm.start_date,
        "end_date": rm.end_date,
        "estimated_duration": rm.estimated_duration,
        "milestones": [
            {"id": r.id, "name": r.name, "due_date": r.due_date, "status": r.status}
            for r in rows
        ],
        "tasks": schedule,
    }


@router.get("/{project_id}/roadmap/export-gantt")
def export_roadmap_gantt(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
    project, data = build_data(project_id, start_date or date.today(), deadline, db)
    name = getattr(project, "title", None) or getattr(project, "name", None) or "Project " + str(project_id)
    svg = build_gantt_svg(data, name)
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Content-Disposition": 'attachment; filename="gantt_project_' + str(project_id) + '.svg"'
        },
    )


@router.get("/{project_id}/roadmap/export")
def export_roadmap(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
    project, data = build_data(project_id, start_date or date.today(), deadline, db)
    name = getattr(project, "name", None) or getattr(project, "title", None) or f"Project {project_id}"
    pdf = build_roadmap_pdf(data, name)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="roadmap_project_{project_id}.pdf"'
        },
    )

from datetime import datetime as _dt
from app.models import ProjectModule as _PM, Roadmap as _RM, RoadmapMilestone as _MS
from app.services.roadmap_plan import detect_conflicts, build_milestones, level_by_role


def _generate_plan(project_id: int, start, dl, db):
    project, data = build_data(project_id, start, dl, db)
    roles = {t.id: t.role for t in db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()}
    names = {m.id: m.name for m in db.query(_PM).filter(_PM.project_id == project_id).all()}
    conflicts = detect_conflicts(data["items"], roles, dl, start)
    milestones = build_milestones(data["items"], names, start)
    return project, data, conflicts, milestones


@router.post("/{project_id}/roadmap/generate")
def generate_roadmap(
    project_id: int,
    start_date: date | None = None,
    deadline: date | None = None,
    db: Session = Depends(get_db),
):
    project, data = build_data(project_id, start_date, deadline, db)
    start = start_date or (project.start_date.date() if project.start_date else date.today())
    dl = deadline or (project.deadline.date() if project.deadline else None)
    project, data, conflicts, milestones = _generate_plan(project_id, start, dl, db)
    rm = _RM(
        project_id=project_id,
        start_date=_dt.combine(start, _dt.min.time()),
        end_date=_dt.combine(data["finish_date"], _dt.min.time()) if data["finish_date"] else None,
        estimated_duration=data["total_days"],
        status="Generated",
    )
    db.add(rm)
    db.commit()
    db.refresh(rm)
    saved = []
    for m in milestones:
        row = _MS(roadmap_id=rm.id, name=m["name"], due_date=_dt.combine(m["due_date"], _dt.min.time()) if m["due_date"] else None, status="Pending")
        db.add(row)
        saved.append(row)
    db.commit()
    for row in saved:
        db.refresh(row)
    return {
        "roadmap_id": rm.id,
        "start_date": rm.start_date,
        "end_date": rm.end_date,
        "total_days": data["total_days"],
        "critical_path": [i["task_id"] for i in data["items"] if i.get("is_critical")],
        "schedule": data["items"],
        "milestones": [{"id": r.id, "name": r.name, "due_date": r.due_date, "status": r.status} for r in saved],
        "conflicts": conflicts,
    }


def _add_ms(project_id, payload, db):
    rm = db.query(_RM).filter(_RM.project_id == project_id).order_by(_RM.id.desc()).first()
    if not rm:
        raise HTTPException(status_code=400, detail="Generate a roadmap first")
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Milestone name is required")
    due = payload.get("due_date")
    row = _MS(roadmap_id=rm.id, name=name, due_date=_dt.fromisoformat(due) if due else None, status=payload.get("status") or "Pending")
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "due_date": row.due_date, "status": row.status}


@router.post("/{project_id}/roadmap/milestones", status_code=201)
def add_milestone(project_id: int, payload: dict, db: Session = Depends(get_db)):
    return _add_ms(project_id, payload, db)


@router.patch("/{project_id}/roadmap/milestones/{milestone_id}")
def update_milestone(project_id: int, milestone_id: int, payload: dict, db: Session = Depends(get_db)):
    row = db.query(_MS).filter(_MS.id == milestone_id).first()
    _ok = False
    if row:
        _rm = db.query(_RM).filter(_RM.id == row.roadmap_id).first()
        if _rm and _rm.project_id == project_id:
            _ok = True
    if not _ok:
        row = None
    if not row:
        raise HTTPException(status_code=404, detail="Milestone not found")
    if payload.get("name"):
        row.name = payload["name"]
    if payload.get("due_date"):
        row.due_date = _dt.fromisoformat(payload["due_date"])
    if payload.get("status"):
        row.status = payload["status"]
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "due_date": row.due_date, "status": row.status}


@router.delete("/{project_id}/roadmap/milestones/{milestone_id}")
def delete_milestone(project_id: int, milestone_id: int, db: Session = Depends(get_db)):
    row = db.query(_MS).filter(_MS.id == milestone_id).first()
    _ok = False
    if row:
        _rm = db.query(_RM).filter(_RM.id == row.roadmap_id).first()
        if _rm and _rm.project_id == project_id:
            _ok = True
    n = 0
    if _ok:
        db.delete(row)
        n = 1
    db.commit()
    return {"deleted": bool(n)}
