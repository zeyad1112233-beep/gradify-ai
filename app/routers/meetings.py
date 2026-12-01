import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectMeeting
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