import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Project,
    ProjectAnalysis,
    ProjectModule,
    ProjectTask,
    ChatSession,
    ChatMessage,
)
from app.schemas import ChatIn, ChatOut
from app.services.chat import answer_question
from app.services.rag import rebuild_chunks, retrieve

router = APIRouter(prefix="/api/v1/projects", tags=["AI Chat"])


def get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def build_context(db: Session, project_id: int) -> str:
    parts = []

    analysis = (
        db.query(ProjectAnalysis)
        .filter(ProjectAnalysis.project_id == project_id)
        .first()
    )
    if analysis:
        summary = getattr(analysis, "summary", None)
        if summary:
            parts.append("PROJECT SUMMARY:\n" + str(summary))
        raw = getattr(analysis, "requirements", None) or getattr(analysis, "requirements_json", None)
        if raw:
            try:
                items = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                items = [raw]
            parts.append("REQUIREMENTS:\n" + "\n".join("- " + str(i) for i in items))

    modules = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .order_by(ProjectModule.id)
        .all()
    )
    if modules:
        lines = []
        for m in modules:
            lines.append(f"- {m.name} | priority: {m.priority} | {m.description}")
        parts.append("MODULES:\n" + "\n".join(lines))

    tasks = (
        db.query(ProjectTask)
        .join(ProjectModule, ProjectTask.module_id == ProjectModule.id)
        .filter(ProjectModule.project_id == project_id)
        .order_by(ProjectTask.id)
        .all()
    )
    if tasks:
        lines = []
        for t in tasks:
            lines.append(f"- {t.title} | {getattr(t, 'estimate_hours', 0)}h | {getattr(t, 'priority', 'Medium')} | {t.description}")
        parts.append("TASKS:\n" + "\n".join(lines))

    if not parts:
        return "(no analysis, modules or tasks for this project yet)"
    return "\n\n".join(parts)


@router.post("/{project_id}/srs/chunks")
def build_srs_chunks(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    count = rebuild_chunks(db, project_id)
    if count == 0:
        raise HTTPException(status_code=400, detail="No SRS text found for this project")
    return {"chunks": count}


@router.post("/{project_id}/chat", response_model=ChatOut)
def chat(project_id: int, payload: ChatIn, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)

    session = None
    if payload.session_id is not None:
        session = (
            db.query(ChatSession)
            .filter(
                ChatSession.id == payload.session_id,
                ChatSession.project_id == project_id,
            )
            .first()
        )
        if not session:
            raise HTTPException(status_code=404, detail="Chat session not found")

    if session is None:
        session = ChatSession(project_id=project_id, title=payload.question[:60])
        db.add(session)
        db.commit()
        db.refresh(session)

    history = [
        {"role": m.role, "content": m.content}
        for m in db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.id)
        .all()
    ]

    context = build_context(db, project_id)

    excerpts = retrieve(db, project_id, payload.question, 5)
    if excerpts:
        joined = "\n\n".join(
            f"[SRS {i + 1}] {e['content']}" for i, e in enumerate(excerpts)
        )
        context = context + "\n\nSRS EXCERPTS:\n" + joined

    answer = answer_question(payload.question, context, history)

    sources = [
        f"SRS {i + 1}: " + e["content"][:80].replace("\n", " ")
        for i, e in enumerate(excerpts)
    ]

    db.add(ChatMessage(session_id=session.id, role="user", content=payload.question))
    db.add(ChatMessage(session_id=session.id, role="assistant", content=answer))
    db.commit()

    return ChatOut(session_id=session.id, answer=answer, sources=sources)


@router.get("/{project_id}/chat/sessions")
def list_sessions(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.project_id == project_id)
        .order_by(ChatSession.id.desc())
        .all()
    )
    return [{"id": s.id, "title": s.title, "created_at": s.created_at} for s in sessions]


@router.get("/{project_id}/chat/sessions/{session_id}")
def session_messages(project_id: int, session_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.project_id == project_id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found")
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.id)
        .all()
    )
    return [
        {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at}
        for m in messages
    ]


@router.delete("/{project_id}/chat/sessions/{session_id}")
def delete_session(project_id: int, session_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.project_id == project_id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found")
    db.query(ChatMessage).filter(ChatMessage.session_id == session_id).delete()
    db.delete(session)
    db.commit()
    return {"deleted": True}


@router.get("/{project_id}/chat/suggestions")
def chat_suggestions(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    modules = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id, ProjectModule.status != "Rejected")
        .order_by(ProjectModule.id)
        .all()
    )
    suggestions = [
        "What are the modules in this project?",
        "What are the highest priority tasks?",
        "How long will the project take?",
        "What are the main risks or ambiguities in the SRS?",
    ]
    for m in modules[:3]:
        suggestions.append("Explain the " + m.name + " module and its tasks")
    return {"suggestions": suggestions}