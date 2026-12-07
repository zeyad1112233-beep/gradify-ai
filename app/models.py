# ===== FILE: app/models.py ===== (paste this into app/models.py)
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from app.database import Base

class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    code = Column(String(50), nullable=True)
    project_type = Column(String(50), nullable=True)
    status = Column(String(50), nullable=True)
    academic_year_id = Column(Integer, nullable=True)
    # additions (not in SRS, needed by the AI roadmap)
    start_date = Column(DateTime, nullable=True)
    deadline = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # team roles as a JSON list, e.g. ["UI", "Frontend", "Backend", "AI", "Testing"]
    team_roles = Column(Text, nullable=True)


class SRSDocument(Base):
    __tablename__ = "srs_documents"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(Integer, nullable=True)
    version = Column(String(20), default="v1.0")
    status = Column(String(30), default="UPLOADED")
    uploaded_by = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    extracted_text = Column(Text, nullable=True)


class ProjectAnalysis(Base):
    __tablename__ = "project_analyses"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    srs_id = Column(Integer, ForeignKey("srs_documents.id"), nullable=False)
    summary = Column(Text, nullable=True)
    requirements = Column(Text, nullable=True)
    # additions (SRS 2-FR-01: overview, objectives and scope are separate outputs)
    overview = Column(Text, nullable=True)
    objectives = Column(Text, nullable=True)
    scope = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ProjectModule(Base):
    __tablename__ = "project_modules"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    analysis_id = Column(Integer, ForeignKey("project_analyses.id"), nullable=False)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    priority = Column(Text, nullable=True)
    requirement_mapping = Column(Text, nullable=True)
    depends_on = Column(Text, nullable=True)
    status = Column(Text, default="AI-Generated")
    reasoning = Column(Text, nullable=True)


class ProjectTask(Base):
    __tablename__ = "project_tasks"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    module_id = Column(Integer, ForeignKey("project_modules.id"), nullable=False)
    title = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    estimate_hours = Column(Integer, nullable=True)
    depends_on = Column(Text, nullable=True)
    priority = Column(Text, default="Medium")
    status = Column(Text, default="AI-Generated")
    # which team role does this task belong to (UI / Frontend / Backend / AI / Testing ...)
    role = Column(Text, nullable=True)


class ProjectMeeting(Base):
    __tablename__ = "project_meetings"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    notes = Column(Text, nullable=False)
    summary = Column(Text, nullable=True)
    decisions = Column(Text, nullable=True)
    title = Column(Text, nullable=True)
    meeting_date = Column(DateTime, nullable=True)
    participants = Column(Text, nullable=True)
    key_points = Column(Text, nullable=True)
    action_items = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ProjectInsight(Base):
    __tablename__ = "project_insights"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    actors = Column(Text, nullable=True)
    technologies = Column(Text, nullable=True)
    dependencies = Column(Text, nullable=True)
    ambiguities = Column(Text, nullable=True)
    missing_info = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    _tablename_ = "chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    title = Column(Text, default="New chat")
    created_at = Column(DateTime, default=datetime.utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    _tablename_ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("chat_sessions.id"), nullable=False)
    role = Column(Text, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SRSChunk(Base):
    __tablename__ = "srs_chunks"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    vector = Column(Text, nullable=True)  # 6-FR-02 embedding JSON


class RoadmapOverride(Base):
    __tablename__ = "roadmap_overrides"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    task_id = Column(Integer, nullable=False)
    start_date = Column(Text, nullable=True)
    end_date = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ProjectRecommendation(Base):
    __tablename__ = "project_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    title = Column(Text, nullable=False)
    reason = Column(Text, default="")
    priority = Column(Text, default="Medium")
    status = Column(Text, default="New")
    type = Column(Text, default="Planning")
    task_id = Column(Integer, nullable=True)
    action = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Roadmap(Base):
    __tablename__ = "roadmaps"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    estimated_duration = Column(Integer, nullable=True)
    status = Column(String(30), default="Draft")
    created_at = Column(DateTime, default=datetime.utcnow)


class RoadmapMilestone(Base):
    __tablename__ = "roadmap_milestones"

    id = Column(Integer, primary_key=True, index=True)
    roadmap_id = Column(Integer, ForeignKey("roadmaps.id"), nullable=False)
    name = Column(Text, nullable=False)
    due_date = Column(DateTime, nullable=True)
    status = Column(String(30), default="Pending")


class ReadmeConfig(Base):
    __tablename__ = "readme_configs"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    title = Column(Text, nullable=False)
    content = Column(Text, nullable=True)
    tech_stack = Column(Text, nullable=True)
    sections = Column(Text, nullable=True)
    synced_to_git = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class SRSIssue(Base):
    __tablename__ = "srs_issues"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    srs_id = Column(Integer, nullable=True)
    rule = Column(Text, nullable=True)
    target = Column(Text, nullable=True)
    suggestion = Column(Text, nullable=True)
    severity = Column(Text, default="MEDIUM")
    created_at = Column(DateTime, default=datetime.utcnow)


class AcademicReport(Base):
    __tablename__ = "academic_reports"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    title = Column(Text, nullable=False)
    report_type = Column(Text, default="WEEKLY")
    content_json = Column(Text, nullable=True)
    created_by = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ProjectDiagram(Base):
    __tablename__ = "project_diagrams"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    diagram_type = Column(Text, nullable=False)
    feature_scope = Column(Text, nullable=True)
    mermaid_code = Column(Text, nullable=True)
    explanation = Column(Text, nullable=True)
    priority = Column(Text, default="MEDIUM")
    image_svg_path = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
