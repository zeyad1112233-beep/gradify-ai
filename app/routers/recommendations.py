import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask
from app.schemas import RecommendationOut
from app.services.recommend import build_facts, make_recommendations
from app.services.roadmap import build_roadmap, enrich

router = APIRouter(prefix="/api/v1/projects", tags=["Recommendations"])


@router.get("/{project_id}/recommendations", response_model=list[RecommendationOut])
def get_recommendations(
    project_id: int,
    days_available: int | None = None,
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
    data = enrich(build_roadmap(tasks))
    facts = build_facts(data, days_available)
    return [RecommendationOut(**r) for r in make_recommendations(facts)]