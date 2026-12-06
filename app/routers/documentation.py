import json
import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AcademicReport,
    Project,
    ProjectDiagram,
    ProjectMeeting,
    ProjectTask,
    ReadmeConfig,
    SRSDocument,
    SRSIssue,
)
from app.schemas import (
    DiagramSuggestRequest,
    ReadmeRequest,
    ReportCompileRequest,
    SrsAnalyzeRequest,
)
from app.services.llm import ask_llm, ask_llm_json

router = APIRouter(prefix="/api/v1/documentation", tags=["Documentation"])

REPO_RE = re.compile(r"^https?://(www\.)?(github|gitlab)\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?$")


def _project(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _strip_fence(raw: str) -> str:
    text = (raw or "").strip()
    text = re.sub(r"^[A-Za-z]*", "", text).strip()
    text = re.sub(r"$", "", text).strip()
    return text


@router.post("/generate-readme")
def generate_readme(payload: ReadmeRequest, db: Session = Depends(get_db)):
    _project(payload.projectId, db)
    title = (payload.projectTitle or "").strip()
    desc = (payload.description or "").strip()
    if not title or not desc:
        raise HTTPException(status_code=400, detail="Project Title and Short Description are required")
    repo = (payload.repositoryUrl or "").strip()
    if repo and not REPO_RE.match(repo):
        raise HTTPException(status_code=400, detail="Repository URL is invalid.")
    if not payload.techStack:
        raise HTTPException(status_code=400, detail="Select at least one tech stack tag")

    sections = payload.sections or ["badges", "features", "installation", "team", "license"]
    prompt = (
        "Write a production-ready GitHub README.md for a university graduation project.\n"
        f"Title: {title}\nDescription: {desc}\n"
        f"Repository: {repo or 'not provided'}\nLicense: {payload.licenseType or 'MIT'}\n"
        f"Tech stack: {', '.join(payload.techStack)}\n"
        f"Sections in this order: {', '.join(sections)}\n"
        + (f"Extra team instruction: {payload.aiPrompt}\n" if payload.aiPrompt else "")
        + "Rules: output ONLY GitHub-flavoured Markdown, one H1 at the top, "
        "use shields.io badge markdown in the badges section, no outer code fence, "
        "no placeholders, under 120 lines."
    )
    try:
        markdown = _strip_fence(ask_llm(prompt))
    except Exception:
        raise HTTPException(status_code=504, detail="AI generation timed out. Please retry.")
    if not markdown:
        raise HTTPException(status_code=504, detail="AI generation timed out. Please retry.")

    row = ReadmeConfig(
        project_id=payload.projectId,
        title=title,
        content=markdown,
        tech_stack=json.dumps(payload.techStack),
        sections=json.dumps(sections),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"readmeId": row.id, "markdownContent": markdown, "status": "SUCCESS"}


@router.post("/srs/analyze")
def analyze_srs(payload: SrsAnalyzeRequest, db: Session = Depends(get_db)):
    _project(payload.projectId, db)
    text = (payload.rawText or "").strip()
    srs_id = payload.srsId
    if not text:
        q = db.query(SRSDocument).filter(SRSDocument.project_id == payload.projectId)
        doc = q.filter(SRSDocument.id == srs_id).first() if srs_id else q.order_by(SRSDocument.id.desc()).first()
        if not doc or not (doc.extracted_text or "").strip():
            raise HTTPException(status_code=400, detail="No valid SRS document found for analysis.")
        text = doc.extracted_text
        srs_id = doc.id

    prompt = (
        "You are an IEEE 830 requirements auditor. Analyse the SRS text below and return JSON:\n"
        '{"issues":[{"rule":"AMBIGUITY|NOT_VERIFIABLE|MISSING_SCOPE|INCOMPLETE",'
        '"target":"<the exact words from the text>",'
        '"suggestion":"<concrete fix>","severity":"HIGH|MEDIUM|LOW"}],'
        '"parsedRequirements":[{"id":"FR-01","category":"Functional|Performance|Security|Usability|Data",'
        '"text":"<rewritten, verifiable requirement>"}]}\n'
        "Rules: quote targets exactly as written, flag vague words (fast, many, easy, user-friendly, etc.), "
        "max 15 issues, at least 5 parsedRequirements with unique ids, return ONLY JSON.\n\nSRS TEXT:\n"
        + text[:14000]
    )
    try:
        data = ask_llm_json(prompt)
    except Exception:
        raise HTTPException(status_code=502, detail="Document content could not be parsed by AI.")
    issues = data.get("issues") if isinstance(data, dict) else None
    reqs = data.get("parsedRequirements") if isinstance(data, dict) else None
    if not isinstance(issues, list) or not isinstance(reqs, list):
        raise HTTPException(status_code=502, detail="Document content could not be parsed by AI.")

    db.query(SRSIssue).filter(SRSIssue.project_id == payload.projectId).delete()
    for item in issues:
        db.add(SRSIssue(
            project_id=payload.projectId,
            srs_id=srs_id,
            rule=str(item.get("rule") or "AMBIGUITY")[:50],
            target=str(item.get("target") or "")[:1000],
            suggestion=str(item.get("suggestion") or ""),
            severity=str(item.get("severity") or "MEDIUM")[:20],
        ))
    db.commit()
    critical = len([i for i in issues if str(i.get("severity", "")).upper() == "HIGH"])
    return {
        "srsId": srs_id,
        "issues": issues,
        "parsedRequirements": reqs,
        "criticalErrors": critical,
    }


@router.post("/reports/compile")
def compile_report(payload: ReportCompileRequest, db: Session = Depends(get_db)):
    project = _project(payload.projectId, db)
    if not (payload.includeTasks or payload.includeMeetings):
        raise HTTPException(status_code=400, detail="Select at least one data source")

    tasks = db.query(ProjectTask).filter(ProjectTask.project_id == payload.projectId).all()
    done_status = ("done", "completed", "closed", "finished")
    done = [t.title for t in tasks if (t.status or "").lower() in done_status]
    open_tasks = [t.title for t in tasks if (t.status or "").lower() not in done_status]
    if payload.includeTasks and not done:
        raise HTTPException(status_code=400, detail="No completed tasks found in selected date range.")

    meetings = []
    if payload.includeMeetings:
        rows = (
            db.query(ProjectMeeting)
            .filter(ProjectMeeting.project_id == payload.projectId)
            .order_by(ProjectMeeting.id.desc())
            .limit(5)
            .all()
        )
        meetings = [
            {"summary": m.summary or "", "decisions": m.decisions or "", "actionItems": m.action_items or ""}
            for m in rows
        ]

    evidence = {
        "project": project.title,
        "reportType": payload.reportType,
        "completedTasks": done[:40],
        "openTasks": open_tasks[:40],
        "meetings": meetings,
        "teamNotes": payload.notes or "",
    }
    prompt = (
        "Write an academic progress report for a university graduation project. Return JSON only:\n"
        '{"title":"<report title>","sections":{"summary":"<formal academic prose, 120-180 words>",'
        '"accomplishments":["..."],"inProgress":["..."],"blockers":["..."]}}\n'
        "Rules: formal third-person academic English, convert task titles into prose, "
        "never invent facts, blockers may be empty, return ONLY JSON.\n\nPROJECT DATA:\n"
        + json.dumps(evidence, ensure_ascii=False)[:12000]
    )
    try:
        data = ask_llm_json(prompt)
    except Exception:
        raise HTTPException(status_code=500, detail="Report compilation failed.")
    if not isinstance(data, dict) or not isinstance(data.get("sections"), dict):
        raise HTTPException(status_code=500, detail="Report compilation failed.")

    sections = data["sections"]
    title = (payload.title or data.get("title") or payload.reportType.title() + " Progress Report").strip()
    row = AcademicReport(
        project_id=payload.projectId,
        title=title,
        report_type=payload.reportType,
        content_json=json.dumps(sections, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"reportId": row.id, "title": title, "reportType": payload.reportType, "sections": sections}


MERMAID_OK = (
    "graph", "flowchart", "sequenceDiagram", "classDiagram", "erDiagram",
    "stateDiagram", "journey", "gantt", "pie", "mindmap", "timeline",
)


@router.post("/diagrams/suggest")
def suggest_diagram(payload: DiagramSuggestRequest, db: Session = Depends(get_db)):
    _project(payload.projectId, db)
    dtype = (payload.diagramType or "AUTO").strip().upper()

    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.project_id == payload.projectId)
        .order_by(SRSDocument.id.desc())
        .first()
    )
    srs_text = ((doc.extracted_text or "")[:9000]) if doc else ""
    if not srs_text.strip():
        raise HTTPException(status_code=400, detail="At least one valid SRS requirement block must exist")

    if dtype in ("AUTO", "RECOMMEND", "ALL"):
        prompt = (
            "You are a UML consultant. From the SRS below, recommend the diagrams this team still needs. "
            'Return JSON only: {"recommended":[{"diagramType":"USE_CASE|SEQUENCE|CLASS|COMPONENT|ERD",'
            '"featureScope":"<feature>","reason":"<why it is needed>","priority":"HIGH|MEDIUM|LOW"}]} '
            "Max 6 items ordered by priority. Return ONLY JSON.\n\nSRS:\n" + srs_text
        )
        try:
            data = ask_llm_json(prompt)
        except Exception:
            raise HTTPException(status_code=502, detail="Failed to parse system architecture specs.")
        recs = data.get("recommended") if isinstance(data, dict) else None
        if not isinstance(recs, list):
            raise HTTPException(status_code=502, detail="Failed to parse system architecture specs.")
        return {"diagramType": "AUTO", "recommended": recs}

    scope = (payload.featureScope or "").strip() or "the whole system"
    prompt = (
        f"Write valid Mermaid.js code for a {dtype} diagram covering: {scope}.\n"
        'Return JSON only: {"mermaidCode":"<code>","explanation":"<one sentence>"}\n'
        "Rules: the first line must be the diagram keyword (sequenceDiagram, classDiagram, erDiagram, "
        "flowchart TD, stateDiagram-v2), valid Mermaid syntax only, no markdown fence, max 30 nodes. "
        "Return ONLY JSON.\n\nSRS CONTEXT:\n" + srs_text
    )
    try:
        data = ask_llm_json(prompt)
    except Exception:
        raise HTTPException(status_code=502, detail="Failed to parse system architecture specs.")
    data = data if isinstance(data, dict) else {}
    code = _strip_fence(str(data.get("mermaidCode") or ""))
    if not code:
        raise HTTPException(status_code=502, detail="Failed to parse system architecture specs.")
    first = code.split("\n")[0].strip()
    if not first.startswith(MERMAID_OK):
        raise HTTPException(status_code=422, detail="Mermaid syntax error: unrecognized diagram keyword on line 1.")

    row = ProjectDiagram(
        project_id=payload.projectId,
        diagram_type=dtype,
        feature_scope=scope,
        mermaid_code=code,
        explanation=str(data.get("explanation") or ""),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "diagramId": row.id,
        "diagramType": dtype,
        "mermaidCode": code,
        "explanation": row.explanation,
    }
