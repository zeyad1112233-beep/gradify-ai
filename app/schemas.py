# ===== FILE: app/schemas.py ===== (paste this into app/schemas.py)
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field
from datetime import date


class ProjectCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    code: str | None = None
    project_type: str | None = None
    academic_year_id: int | None = None


class ProjectOut(BaseModel):
    id: int
    title: str
    code: str | None = None
    project_type: str | None = None
    status: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ProjectReview(BaseModel):
    decision: Literal["Approved", "Rejected"]


class SRSOut(BaseModel):
    id: int
    project_id: int
    file_name: str
    file_size: int | None = None
    version: str | None = None
    status: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AnalysisOut(BaseModel):
    id: int
    project_id: int
    srs_id: int
    summary: str | None = None
    overview: str | None = None
    objectives: list[str] = []
    scope: list[str] = []
    requirements: list[str]
    created_at: datetime


class ModuleOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    priority: str = "Medium"
    status: str = "AI-Generated"
    requirements: list[str] = []
    depends_on: list[str] = []
    reasoning: str | None = None


class ModuleCreate(BaseModel):
    name: str
    description: str | None = None
    priority: str = "Medium"


class ModuleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    priority: str | None = None


class TaskOut(BaseModel):
    id: int
    module_id: int
    title: str
    description: str | None = None
    estimate_hours: int | None = None
    priority: str = "Medium"
    status: str = "AI-Generated"
    depends_on: list[str] = []
    role: str | None = None


class TaskCreate(BaseModel):
    module_id: int
    title: str
    description: str | None = None
    estimate_hours: int | None = None
    priority: str = "Medium"
    depends_on: list[str] = []
    role: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    estimate_hours: int | None = None
    priority: str | None = None
    depends_on: list[str] | None = None
    role: str | None = None


class RoadmapItemOut(BaseModel):
    task_id: int
    module_id: int
    title: str
    estimate_hours: int
    start_day: int
    end_day: int
    depends_on: list[str] = []
    is_critical: bool = False
    start_date: date | None = None
    end_date: date | None = None


class MilestoneOut(BaseModel):
    module_id: int
    start_day: int
    end_day: int
    end_date: date | None = None


class RoadmapOut(BaseModel):
    total_days: int
    finish_date: date | None = None
    warning: str | None = None
    milestones: list[MilestoneOut]
    items: list[RoadmapItemOut]


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    session_id: int | None = None


class ChatOut(BaseModel):
    session_id: int
    answer: str
    sources: list[str] = []


class MeetingIn(BaseModel):
    notes: str
    title: str | None = None
    meeting_date: datetime | None = None
    participants: list[str] = []


class MeetingOut(BaseModel):
    id: int
    title: str | None = None
    meeting_date: datetime | None = None
    participants: list[str] = []
    summary: str | None = None
    key_points: list[str] = []
    decisions: list[str] = []
    action_items: list = []
    created_at: datetime


class RecommendationOut(BaseModel):
    title: str
    reason: str
    priority: str


class InsightOut(BaseModel):
    id: int
    actors: list[str] = []
    technologies: list[str] = []
    dependencies: list[str] = []
    ambiguities: list[str] = []
    missing_info: list[str] = []
    created_at: datetime


class InsightEdit(BaseModel):
    actors: list[str] | None = None
    technologies: list[str] | None = None
    dependencies: list[str] | None = None
    ambiguities: list[str] | None = None
    missing_info: list[str] | None = None


class RoadmapTaskUpdate(BaseModel):
    start_date: str | None = None
    end_date: str | None = None


class AnalysisUpdate(BaseModel):
    summary: str | None = None
    requirements: list[str] | None = None


class ReadmeRequest(BaseModel):
    projectId: int
    projectTitle: str = ""
    description: str = ""
    repositoryUrl: str | None = None
    licenseType: str | None = None
    techStack: list[str] = []
    sections: list[str] = []
    aiPrompt: str | None = None


class SrsAnalyzeRequest(BaseModel):
    projectId: int
    srsId: int | None = None
    rawText: str | None = None


class ReportCompileRequest(BaseModel):
    projectId: int
    reportType: str = "WEEKLY"
    title: str | None = None
    startDate: str | None = None
    endDate: str | None = None
    includeGit: bool = False
    includeTasks: bool = True
    includeMeetings: bool = True
    includeFeedback: bool = False
    notes: str | None = None


class DiagramSuggestRequest(BaseModel):
    projectId: int
    diagramType: str = "AUTO"
    featureScope: str | None = None
