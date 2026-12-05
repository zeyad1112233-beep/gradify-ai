import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project
from app.services.ui_from_image import ui_from_image

router = APIRouter(prefix="/api/v1/projects", tags=["AI UI Builder"])

OUT_DIR = "generated_ui"
ALLOWED = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@router.post("/{project_id}/ui/from-image", status_code=201)
async def build_ui_from_image(
    project_id: int,
    request: Request,
    filename: str,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Image is empty")
    ext = os.path.splitext(filename or "")[1].lower()
    mime = ALLOWED.get(ext)
    if not mime:
        raise HTTPException(status_code=400, detail="Use PNG, JPG or WEBP")
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image is larger than 8MB")
    try:
        result = ui_from_image(raw, mime)
    except Exception as e:
        raise HTTPException(status_code=502, detail="Could not read the image: " + str(e)[:200])
    os.makedirs(OUT_DIR, exist_ok=True)
    name = (result["title"] or "ui").replace(" ", "_")[:40]
    path = os.path.join(OUT_DIR, uuid.uuid4().hex[:8] + "_" + name + ".html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(result["html"])
    return {"file": path, "title": result["title"], "notes": result["notes"], "html": result["html"]}
