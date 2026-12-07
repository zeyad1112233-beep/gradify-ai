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
from app.models import ProjectInsight
from app.services.codebase import build_codebase_block, check_answer_imports

router = APIRouter(prefix="/api/v1/projects", tags=["AI Chat"])


def get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def build_context(db: Session, project_id: int) -> str:
    parts = []

    project = db.query(Project).filter(Project.id == project_id).first()
    if project:
        line = "PROJECT: " + str(project.title)
        if project.project_type:
            line += " | type: " + str(project.project_type)
        parts.append(line)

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

    insight = (
        db.query(ProjectInsight)
        .filter(ProjectInsight.project_id == project_id)
        .first()
    )
    if insight and insight.technologies:
        techs = insight.technologies
        try:
            techs = json.loads(techs)
        except Exception:
            pass
        if isinstance(techs, list):
            techs = ", ".join(str(t) for t in techs)
        parts.append("PROJECT STACK:\n" + str(techs))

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

    payload.question = (payload.question or "").strip()
    if not payload.question:
        raise HTTPException(status_code=400, detail="Ask a question first")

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
    try:
        from app.routers.roadmap import build_data
        _, rm = build_data(project_id, None, None, db)
        if rm and rm.get("total_days"):
            context += "\n\nROADMAP (computed): total %s days, finish %s." % (rm.get("total_days"), rm.get("finish_date"))
            crit = [t.get("title") for t in (rm.get("items") or []) if t.get("is_critical")]
            if crit:
                context += " Critical path tasks: " + "; ".join(crit) + "."
            items = rm.get("items") or []
            if items:
                context += " Schedule: " + "; ".join("%s (days %s-%s)" % (t.get("title"), t.get("start_day"), t.get("end_day")) for t in items[:12]) + "."
    except Exception:
        pass

    code_block = build_codebase_block(payload.question)
    if code_block:
        context = context + "\n\n" + code_block

    excerpts = retrieve(db, project_id, payload.question, 5)
    if excerpts:
        joined = "\n\n".join(
            f"[SRS {i + 1}] {e['content']}" for i, e in enumerate(excerpts)
        )
        context = context + "\n\nSRS EXCERPTS:\n" + joined

    guide = (
        "HOW TO ANSWER v3:\n"
        "- You are this project's senior engineer, pairing with its owner.\n"
        "- Reply in the language the user asked in; keep technical terms in English.\n"
        "- Stay on the stack above. If none is listed, use FastAPI + SQLAlchemy + SQLite + JWT and say so in one line.\n"
        "- Never stop at 'the project data does not contain this'. The SRS gives the rules; the implementation is your job.\n"
        "- The project already has code. For a file that already exists, print ONLY the lines to add or change and where they go. Never print a full replacement for an existing file.\n"
        "- The PROJECT CODEBASE block above is the real code. Reuse its real file paths, class names and helpers; never invent a module, table or helper that is not there.\n"
        "- Never redeclare engine, Base, SessionLocal, get_db, the FastAPI app, or a model that already exists. Import them.\n"
        "- Secrets (SECRET_KEY, API keys, DB URL) come from app/config.py or os.environ, never hardcoded.\n"
        "- Production-ready only: hash passwords with passlib bcrypt, real JWTs with python-jose carrying exp, a separate refresh token with its own exp, no mock or placeholder tokens, no chained assignments like a = b = expr.\n"
        "- New files follow app/main.py, app/models.py, app/schemas.py, app/routers/<name>.py, app/services/<name>.py, app/database.py.\n"
        "- The code must run exactly as printed: every import spelled right and actually used, nothing used that you did not import or define. If you call a helper from another module, print that module's code too.\n"
        "- Before importing a class or function from a project file, check the PROJECT CODEBASE block that it is really defined there. If it is not, print the code that adds it.\n"
        "- Honour every field of the request and every rule above. Never silently drop rememberMe, exp or the refresh token.\n"
        "- Name the pip install line for anything missing.\n"
        "- When the question maps to one of the TASKS or MODULES above, name it and keep to its scope.\n"
        "- Code first, then at most three lines of explanation.\n"
    )
    answer = answer_question(payload.question, guide + context, history)
    warnings = check_answer_imports(answer)
    if warnings:
        answer = answer + "\n\n" + warnings


    def _label(e):
        text = " ".join(e["content"].split())
        cut = text.find(". ")
        if 0 < cut < 120:
            text = text[cut + 2:]
        return text[:90].strip() + "..."

    sources = [f"SRS {i + 1}" for i, e in enumerate(excerpts)]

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

@router.post("/{project_id}/chat/regenerate", response_model=ChatOut)
def regenerate(project_id: int, payload: dict, db: Session = Depends(get_db)):
    session_id = payload.get("session_id")
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.id.desc())
        .all()
    )
    if not msgs:
        raise HTTPException(status_code=400, detail="Nothing to regenerate")
    last_user = None
    for m in msgs:
        if m.role == "user":
            last_user = m
            break
    if not last_user:
        raise HTTPException(status_code=400, detail="No user message found")
    question = last_user.content
    db.query(ChatMessage).filter(
        ChatMessage.session_id == session_id,
        ChatMessage.id >= last_user.id,
    ).delete(synchronize_session=False)
    db.commit()
    return chat(project_id, ChatIn(question=question, session_id=session_id), db)
