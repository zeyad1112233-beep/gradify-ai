import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectTask, ProjectRecommendation
from app.schemas import RecommendationOut
from app.services.recommend import build_facts, make_recommendations
from app.services.recommend_actions import apply_action
from app.services.roadmap import build_roadmap, enrich

router = APIRouter(prefix="/api/v1/projects", tags=["Recommendations"])


def coverage_facts(db: Session, project_id: int) -> str:
    """Requirement coverage lines added to the recommendation facts (8-FR-01)."""
    from app.models import ProjectAnalysis, ProjectModule

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .order_by(ProjectAnalysis.id.desc())
        .first()
    )
    reqs = json.loads(analysis.requirements or "[]") if analysis else []
    if not reqs:
        return ""
    covered = set()
    for m in (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id, ProjectModule.status != "Rejected")
        .all()
    ):
        for txt in json.loads(m.requirement_mapping or "[]"):
            covered.add(" ".join(str(txt).split()).lower())
    missing = [r for r in reqs if " ".join(str(r).split()).lower() not in covered]
    lines = [
        "Analysed requirements: " + str(len(reqs)),
        "Requirements covered by a module: " + str(len(reqs) - len(missing)),
    ]
    if missing:
        lines.append(
            "Requirements with NO module covering them (recommend a module or a "
            "task for these): " + " | ".join(str(r) for r in missing[:12])
        )
    return "\n" + "\n".join(lines)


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
    facts = build_facts(data, days_available) + coverage_facts(db, project_id)
    items = [{k: v for k, v in r.items() if k not in ("action", "type")} for r in make_recommendations(facts)]
    return [RecommendationOut(**r) for r in items]


STATUSES = {
    "accept": "Accepted",
    "reject": "Rejected",
    "review": "Reviewed",
    "dismiss": "Dismissed",
}


def rec_out(r: ProjectRecommendation, db: Session | None = None) -> dict:
    module_id = None
    role = None
    if db is not None and r.task_id:
        task = db.query(ProjectTask).filter(ProjectTask.id == r.task_id).first()
        if task:
            module_id = task.module_id
            role = task.role
    return {
        "id": r.id,
        "title": r.title,
        "reason": r.reason,
        "priority": r.priority,
        "status": r.status,
        "type": r.type or "Planning",
        "task_id": r.task_id,
        "module_id": module_id,
        "role": role,
        "action": json.loads(r.action or "{}"),
    }


@router.post("/{project_id}/recommendations/generate", status_code=201)
def generate_saved_recommendations(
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
    facts = build_facts(enrich(build_roadmap(tasks)), days_available) + coverage_facts(db, project_id)
    items = make_recommendations(facts)

    db.query(ProjectRecommendation).filter(
        ProjectRecommendation.project_id == project_id,
        ProjectRecommendation.status == "New",
    ).delete(synchronize_session=False)

    title_to_id = {r.title.strip().lower(): r.id for r in rows}
    closed = {
        r.title.strip().lower()
        for r in db.query(ProjectRecommendation)
        .filter(ProjectRecommendation.project_id == project_id)
        .all()
        if r.status in ("Dismissed", "Rejected")
    }
    saved = []
    for i in items:
        act = i.get("action") or {}
        tname = str(act.get("task") or "").strip().lower()
        if str(i.get("title", "")).strip().lower() in closed:
            continue
        rec = ProjectRecommendation(
            project_id=project_id,
            title=str(i.get("title", ""))[:150],
            type=str(i.get("type") or "Planning"),
            task_id=title_to_id.get(tname),
            reason=str(i.get("reason", "")),
            priority=str(i.get("priority", "Medium")),
            status="New",
            action=json.dumps(act),
        )
        db.add(rec)
        saved.append(rec)
    db.commit()
    for rec in saved:
        db.refresh(rec)
    return [rec_out(r, db) for r in saved]


@router.get("/{project_id}/recommendations/saved")
def list_saved_recommendations(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    rows = (
        db.query(ProjectRecommendation)
        .filter(ProjectRecommendation.project_id == project_id)
        .order_by(ProjectRecommendation.id)
        .all()
    )
    return [rec_out(r, db) for r in rows]


@router.post("/{project_id}/recommendations/{rec_id}/{action}")
def decide_recommendation(
    project_id: int, rec_id: int, action: str, db: Session = Depends(get_db)
):
    if action not in STATUSES:
        raise HTTPException(status_code=400, detail="Action must be accept, reject, review or dismiss")
    rec = (
        db.query(ProjectRecommendation)
        .filter(
            ProjectRecommendation.id == rec_id,
            ProjectRecommendation.project_id == project_id,
        )
        .first()
    )
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    rec.status = STATUSES[action]
    applied = ""
    if action == "accept":
        applied = apply_action(db, rec)
    db.commit()
    db.refresh(rec)
    out = rec_out(rec, db)
    out["applied"] = applied
    return out