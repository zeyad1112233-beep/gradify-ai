import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, SRSDocument
from app.schemas import SRSOut

router = APIRouter(prefix="/api/v1/projects", tags=["SRS"])

UPLOAD_DIR = "uploads"
ALLOWED = {".pdf", ".docx", ".txt"}


@router.post("/{project_id}/srs", response_model=SRSOut, status_code=201)
async def upload_srs(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX or TXT files are allowed")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    saved_name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, saved_name)
    content = await file.read()
    with open(path, "wb") as f:
        f.write(content)

    doc = SRSDocument(
        project_id=project_id,
        file_name=file.filename,
        file_path=path,
        file_size=len(content),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc