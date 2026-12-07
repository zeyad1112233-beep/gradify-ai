import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import Project, SRSDocument
from app.schemas import SRSOut
from app.services.text_extractor import extract_text

router = APIRouter(prefix="/api/v1/projects", tags=["SRS"])

UPLOAD_DIR = "uploads"
ALLOWED = {".pdf", ".docx", ".txt"}
MAX_SIZE = 25 * 1024 * 1024


@router.post("/{project_id}/srs", response_model=SRSOut, status_code=201)
async def upload_srs(
    project_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX or TXT files are allowed")

    content = await file.read()
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="File is larger than 25MB")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    saved_name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, saved_name)
    with open(path, "wb") as f:
        f.write(content)

    doc = SRSDocument(
        project_id=project_id,
        file_name=file.filename,
        file_path=path,
        file_size=len(content),
        status="PROCESSING",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    background_tasks.add_task(_extract_async, doc.id, path, ext)
    return doc


def _extract_async(doc_id: int, path: str, ext: str) -> None:
    """Extract the SRS text after the upload response so the UI can poll (1-FR-03)."""
    db = SessionLocal()
    try:
        doc = db.query(SRSDocument).filter(SRSDocument.id == doc_id).first()
        if not doc:
            return
        try:
            text = extract_text(path, ext)
            doc.extracted_text = text
            doc.status = "READY" if (text or "").strip() else "EMPTY"
        except Exception as e:
            doc.status = "FAILED"
            print("SRS EXTRACT ERROR:", repr(e))
        db.commit()
        if doc.status == "READY":
            try:
                from app.services.rag import rebuild_chunks
                rebuild_chunks(db, doc.project_id)
            except Exception as e:
                print("CHUNKS ERROR:", repr(e))
    finally:
        db.close()


@router.get("/{project_id}/srs/{srs_id}/status")
def srs_status(project_id: int, srs_id: int, db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")
    st = doc.status or "UPLOADED"
    return {
        "id": doc.id,
        "file_name": doc.file_name,
        "status": st,
        "progress": 100 if st in ("READY", "FAILED", "EMPTY") else 0,
        "characters": len(doc.extracted_text or ""),
        "version": doc.version,
    }


@router.get("/{project_id}/srs/{srs_id}/text")
def get_srs_text(project_id: int, srs_id: int, db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")
    return {"id": doc.id, "characters": len(doc.extracted_text or ""), "text": doc.extracted_text}


@router.get("/{project_id}/srs/{srs_id}/preview")
def preview_srs(project_id: int, srs_id: int, chars: int = 1500, db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")
    text = doc.extracted_text or ""
    chars = max(100, min(chars, 10000))
    return {
        "id": doc.id,
        "file_name": doc.file_name,
        "file_size": doc.file_size,
        "version": doc.version,
        "total_characters": len(text),
        "preview": text[:chars],
    }


@router.put("/{project_id}/srs/{srs_id}", response_model=SRSOut)
async def replace_srs(project_id: int, srs_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX or TXT files are allowed")
    content = await file.read()
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="File is larger than 25MB")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = os.path.join(UPLOAD_DIR, uuid.uuid4().hex + ext)
    with open(path, "wb") as f:
        f.write(content)

    old_path = doc.file_path
    try:
        number = float((doc.version or "v1.0").lstrip("v")) + 0.1
        doc.version = "v" + format(number, ".1f")
    except ValueError:
        doc.version = "v1.1"
    doc.file_name = file.filename
    doc.file_path = path
    doc.file_size = len(content)
    doc.extracted_text = extract_text(path, ext)
    db.commit()
    db.refresh(doc)

    if old_path and os.path.exists(old_path):
        os.remove(old_path)
    return doc


@router.delete("/{project_id}/srs/{srs_id}", status_code=204)
def delete_srs(project_id: int, srs_id: int, db: Session = Depends(get_db)):
    doc = (
        db.query(SRSDocument)
        .filter(SRSDocument.id == srs_id, SRSDocument.project_id == project_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="SRS not found")
    path = doc.file_path
    db.delete(doc)
    db.commit()
    if path and os.path.exists(path):
        os.remove(path)
