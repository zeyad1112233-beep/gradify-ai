import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectMeeting, ProjectModule, ProjectTask
from app.schemas import MeetingIn, MeetingOut
from app.services.meeting import summarize_meeting

router = APIRouter(prefix="/api/v1/projects", tags=["Meeting Summary"])


def to_out(m: ProjectMeeting) -> MeetingOut:
    clean = []
    for a in json.loads(m.action_items or "[]"):
        if isinstance(a, dict):
            clean.append({
                "description": str(a.get("description") or "").strip(),
                "assignee": str(a.get("assignee") or "").strip(),
                "deadline": str(a.get("deadline") or "").strip(),
                "status": str(a.get("status") or "Pending"),
            })
        else:
            clean.append({"description": str(a).strip(), "assignee": "", "deadline": "", "status": "Pending"})
    return MeetingOut(
        id=m.id,
        title=m.title,
        meeting_date=m.meeting_date,
        participants=json.loads(m.participants or "[]"),
        summary=m.summary,
        key_points=json.loads(m.key_points or "[]"),
        decisions=json.loads(m.decisions or "[]"),
        action_items=clean,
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
        title=(body.title or "").strip() or None,
        meeting_date=body.meeting_date,
        participants=json.dumps(body.participants or []),
        notes=body.notes,
        key_points=json.dumps(result.get("key_points", [])),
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


STOP = {"the","a","an","to","for","and","of","in","on","by","with","from","is","be","will","should","need","needs","must","this","that","next"}
def _words(text):
    clean = "".join(c.lower() if c.isalnum() else " " for c in (text or ""))
    return {w for w in clean.split() if len(w) > 2 and w not in STOP}
def _pick_module(text, modules):
    tw = _words(text)
    best, best_score = modules[0], -1
    for mod in modules:
        mw = _words(getattr(mod, "name", "") + " " + getattr(mod, "description", ""))
        score = len(tw & mw)
        if score > best_score:
            best, best_score = mod, score
    return best
def _estimate_hours(text):
    n = len(_words(text))
    if n <= 4:
        return 3
    if n <= 9:
        return 4
    return 6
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
    modules = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .order_by(ProjectModule.id)
        .all()
    )
    if not modules:
        raise HTTPException(status_code=400, detail="No module found. Generate modules first")
    fixed = None
    if module_id is not None:
        fixed = next((x for x in modules if x.id == module_id), None)
        if not fixed:
            raise HTTPException(status_code=404, detail="Module not found")
    existing = {
        (t.title or "").strip().lower()
        for t in db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    }
    created, skipped = [], []
    for item in items:
        if isinstance(item, dict):
            title = str(item.get("description") or "").strip()[:200]
        else:
            title = str(item).strip()[:200]
        if not title:
            continue
        if title.lower() in existing:
            skipped.append(title)
            continue
        module = fixed or _pick_module(title, modules)
        t = ProjectTask(
            project_id=project_id,
            module_id=module.id,
            title=title,
            description="From meeting #" + str(m.id),
            estimate_hours=_estimate_hours(title),
            depends_on="[]",
            priority="Medium",
            status="AI-Generated",
        )
        db.add(t)
        created.append(t)
        existing.add(title.lower())
    db.commit()
    for t in created:
        db.refresh(t)
    return {
        "created": [
            {
                "id": t.id,
                "module_id": t.module_id,
                "title": t.title,
                "estimate_hours": t.estimate_hours,
            }
            for t in created
        ],
        "skipped_duplicates": skipped,
    }


@router.patch("/{project_id}/meetings/{meeting_id}", response_model=MeetingOut)
def update_meeting(project_id: int, meeting_id: int, body: dict, db: Session = Depends(get_db)):
    m = (
        db.query(ProjectMeeting)
        .filter(ProjectMeeting.id == meeting_id, ProjectMeeting.project_id == project_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found")
    if "title" in body:
        m.title = body["title"]
    if "summary" in body:
        m.summary = body["summary"]
    if "key_points" in body:
        m.key_points = json.dumps(body["key_points"] or [])
    if "decisions" in body:
        m.decisions = json.dumps(body["decisions"] or [])
    if "action_items" in body:
        m.action_items = json.dumps(body["action_items"] or [])
    db.commit()
    db.refresh(m)
    return to_out(m)


import io
import re
import zipfile

from fastapi import Request


def _extract_text(filename: str, raw: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            return " ".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, re.S))
        except Exception:
            return ""
    text = raw.decode("utf-8", "ignore")
    if name.endswith(".srt"):
        text = re.sub(r"^\d+\s*$", "", text, flags=re.M)
        text = re.sub(r"\d{2}:\d{2}:\d{2}[,.]\d{3} --> .*$", "", text, flags=re.M)
    return text


@router.post("/{project_id}/meetings/transcript", response_model=MeetingOut, status_code=201)
async def meeting_from_transcript(project_id: int, request: Request, filename: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="File is empty")
    name = filename or "transcript.txt"
    if not name.lower().endswith((".txt", ".srt", ".docx", ".md")):
        raise HTTPException(status_code=400, detail="Unsupported file format. Use TXT, SRT or DOCX")
    text = _extract_text(name, raw).strip()
    if not text:
        raise HTTPException(status_code=400, detail="Could not read text from this file")
    result = summarize_meeting(text)
    meeting = ProjectMeeting(
        project_id=project_id,
        title=name.rsplit(".", 1)[0][:200],
        participants=json.dumps([]),
        notes=text[:20000],
        summary=result["summary"],
        key_points=json.dumps(result.get("key_points", [])),
        decisions=json.dumps(result["decisions"]),
        action_items=json.dumps(result["action_items"]),
    )
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return to_out(meeting)
