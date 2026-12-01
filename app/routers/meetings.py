import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectMeeting, ProjectModule, ProjectTask
from app.schemas import MeetingIn, MeetingOut
from app.services.meeting import summarize_meeting

router = APIRouter(prefix="/api/v1/projects", tags=["Meeting Summary"])


def to_out(m: ProjectMeeting) -> MeetingOut:
    return MeetingOut(
        id=m.id,
        summary=m.summary,
        decisions=json.loads(m.decisions or "[]"),
        action_items=json.loads(m.action_items or "[]"),
        created_at=m.created_at,
    )


@router.post("/{project_id}/meetings", response_model=MeetingOut, status_code=201)
def create_meeting(project_id: int, body: MeetingIn, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not body.notes.strip():
        raise HTTPException(status_code=400, detail="Notes are empty")

    result = summarize_meeting(body.notes)
    meeting = ProjectMeeting(
        project_id=project_id,
        notes=body.notes,
        summary=result["summary"],
        decisions=json.dumps(result["decisions"]),
        action_items=json.dumps(result["action_items"]),
    )
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return to_out(meeting)


@router.get("/{project_id}/meetings", response_model=list[MeetingOut])
def list_meetings(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    rows = (
        db.query(ProjectMeeting)
        .filter(ProjectMeeting.project_id == project_id)
        .order_by(ProjectMeeting.id.desc())
        .all()
    )
    return [to_out(m) for m in rows]



@router.get("/{project_id}/meetings/search", response_model=list[MeetingOut])
def search_meetings(project_id: int, q: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    term = q.strip().lower()
    if not term:
        raise HTTPException(status_code=400, detail="Query is empty")
    rows = (
        db.query(ProjectMeeting)
        .filter(ProjectMeeting.project_id == project_id)
        .order_by(ProjectMeeting.id.desc())
        .all()
    )
    found = []
    for m in rows:
        text = " ".join(
            [m.notes or "", m.summary or "", m.decisions or "", m.action_items or ""]
        ).lower()
        if term in text:
            found.append(to_out(m))
    return found


@router.get("/{project_id}/meetings/{meeting_id}", response_model=MeetingOut)
def get_meeting(project_id: int, meeting_id: int, db: Session = Depends(get_db)):
    m = (
        db.query(ProjectMeeting)
        .filter(ProjectMeeting.id == meeting_id, ProjectMeeting.project_id == project_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found")
    return to_out(m)


@router.post("/{project_id}/meetings/{meeting_id}/action-items/to-tasks", status_code=201)
def action_items_to_tasks(
    project_id: int,
    meeting_id: int,
    module_id: int | None = None,
    db: Session = Depends(get_db),
):
    m = (
        db.query(ProjectMeeting)
        .filter(ProjectMeeting.id == meeting_id, ProjectMeeting.project_id == project_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found")

    items = json.loads(m.action_items or "[]")
    if not items:
        raise HTTPException(status_code=400, detail="No action items in this meeting")

    q = db.query(ProjectModule).filter(ProjectModule.project_id == project_id)
    if module_id is not None:
        module = q.filter(ProjectModule.id == module_id).first()
    else:
        module = q.order_by(ProjectModule.id).first()
    if not module:
        raise HTTPException(status_code=400, detail="No module found. Generate modules first or pass module_id")

    created = []
    for text in items:
        t = ProjectTask(
            project_id=project_id,
            module_id=module.id,
            title=str(text)[:200],
            description="From meeting #" + str(m.id),
            estimate_hours=4,
            depends_on="[]",
            priority="Medium",
            status="AI-Generated",
        )
        db.add(t)
        created.append(t)
    db.commit()
    for t in created:
        db.refresh(t)
    return [
        {"id": t.id, "module_id": t.module_id, "title": t.title, "status": t.status}
        for t in created
    ]
