from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from typing import List
from fastapi import HTTPException

from app.database import get_db
from app.models import Project
from app.schemas import ProjectCreate, ProjectOut, ProjectReview


router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(**data.model_dump(), status="Pending Supervisor Approval")
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=List[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return db.query(Project).all()


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project

@router.patch("/{project_id}/review", response_model=ProjectOut)
def review_project(project_id: int, data: ProjectReview, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status != "Pending Supervisor Approval":
        raise HTTPException(status_code=400, detail="Project already reviewed")
    project.status = data.decision
    db.commit()
    db.refresh(project)
    return project