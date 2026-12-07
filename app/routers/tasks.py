import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, ProjectModule, ProjectTask
from app.schemas import TaskCreate, TaskOut, TaskUpdate
from app.services.idea import normalize_roles
from app.services.tasks import generate_tasks

router = APIRouter(prefix="/api/v1/projects", tags=["AI Tasks"])

PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}


def to_out(task: ProjectTask) -> TaskOut:
    return TaskOut(
        id=task.id,
        module_id=task.module_id,
        title=task.title,
        description=task.description,
        estimate_hours=task.estimate_hours,
        priority=task.priority or "Medium",
        status=task.status or "AI-Generated",
        depends_on=json.loads(task.depends_on or "[]"),
        role=task.role,
    )


def get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def project_roles(project: Project) -> list[dict]:
    """The team's roles for this project, or the default five when none are set."""
    raw = project.team_roles
    try:
        stored = json.loads(raw) if raw else None
    except Exception:
        stored = None
    return normalize_roles(stored)


def get_task_or_404(project_id: int, task_id: int, db: Session) -> ProjectTask:
    get_project_or_404(project_id, db)
    task = (
        db.query(ProjectTask)
        .filter(ProjectTask.id == task_id, ProjectTask.project_id == project_id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def clean_priority(value: str) -> str:
    result = PRIORITIES.get(value.strip().lower())
    if not result:
        raise HTTPException(status_code=400, detail="Priority must be High, Medium or Low")
    return result


def has_cycle(graph: dict, start: str) -> bool:
    stack = list(graph.get(start, []))
    seen = set()
    while stack:
        node = stack.pop()
        if node == start:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, []))
    return False


def check_dependencies(db: Session, project_id: int, title: str, deps: list[str], exclude_id: int | None = None):
    others = (
        db.query(ProjectTask)
        .filter(ProjectTask.project_id == project_id, ProjectTask.status != "Rejected")
        .all()
    )
    graph = {}
    for t in others:
        if t.id != exclude_id:
            graph[t.title] = json.loads(t.depends_on or "[]")
    if title in graph:
        raise HTTPException(status_code=409, detail="Task title already exists")
    for d in deps:
        if d == title or d not in graph:
            raise HTTPException(status_code=400, detail="Unknown dependency: " + d)
    graph[title] = deps
    if has_cycle(graph, title):
        raise HTTPException(status_code=400, detail="Circular dependency")


@router.post("/{project_id}/tasks/generate", response_model=list[TaskOut], status_code=201)
def generate_project_tasks(project_id: int, db: Session = Depends(get_db)):
    project = get_project_or_404(project_id, db)

    modules = (
        db.query(ProjectModule)
        .filter(ProjectModule.project_id == project_id)
        .filter(ProjectModule.status != "Rejected")
        .filter(ProjectModule.status != "AI-Generated")
        .all()
    )
    if not modules:
        raise HTTPException(status_code=400, detail="Accept the modules you want first, then generate their tasks")

    roles = project_roles(project)
    items = generate_tasks(
        [
            {"id": m.id, "name": m.name, "description": m.description, "priority": m.priority}
            for m in modules
        ],
        roles=roles,
    )
    if not items:
        raise HTTPException(status_code=502, detail="AI did not return tasks, try again")

    titles = {i["title"] for i in items}
    graph = {}
    for i in items:
        i["depends_on"] = [d for d in i["depends_on"] if d in titles and d != i["title"]]
        graph[i["title"]] = i["depends_on"]
    for i in items:
        if has_cycle(graph, i["title"]):
            i["depends_on"] = []
            graph[i["title"]] = []

    db.query(ProjectTask).filter(
        ProjectTask.project_id == project_id,
        ProjectTask.status == "AI-Generated",
    ).delete(synchronize_session=False)

    saved = []
    for item in items:
        task = ProjectTask(
            project_id=project_id,
            module_id=item["module_id"],
            title=item["title"],
            description=item["description"],
            estimate_hours=item["estimate_hours"],
            priority=item["priority"],
            status="AI-Generated",
            depends_on=json.dumps(item["depends_on"]),
            role=item.get("role_key") or None,
        )
        db.add(task)
        saved.append(task)
    db.commit()
    for task in saved:
        db.refresh(task)
    return [to_out(t) for t in saved]


@router.get("/{project_id}/tasks", response_model=list[TaskOut])
def list_project_tasks(project_id: int, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    tasks = (
        db.query(ProjectTask)
        .filter(ProjectTask.project_id == project_id)
        .order_by(ProjectTask.id)
        .all()
    )
    return [to_out(t) for t in tasks]


@router.post("/{project_id}/tasks", response_model=TaskOut, status_code=201)
def add_task(project_id: int, body: TaskCreate, db: Session = Depends(get_db)):
    get_project_or_404(project_id, db)
    module = (
        db.query(ProjectModule)
        .filter(ProjectModule.id == body.module_id, ProjectModule.project_id == project_id)
        .first()
    )
    if not module or module.status == "Rejected":
        raise HTTPException(status_code=400, detail="Module not found or rejected")
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    check_dependencies(db, project_id, title, body.depends_on)
    check_hours(body.estimate_hours)

    task = ProjectTask(
        project_id=project_id,
        module_id=body.module_id,
        title=title,
        description=body.description,
        estimate_hours=body.estimate_hours,
        priority=clean_priority(body.priority),
        status="Accepted",
        depends_on=json.dumps(body.depends_on),
        role=body.role,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return to_out(task)


@router.patch("/{project_id}/tasks/{task_id}", response_model=TaskOut)
def edit_task(project_id: int, task_id: int, body: TaskUpdate, db: Session = Depends(get_db)):
    task = get_task_or_404(project_id, task_id, db)

    new_title = task.title
    if body.title is not None:
        new_title = body.title.strip()
        if not new_title:
            raise HTTPException(status_code=400, detail="Title cannot be empty")
    new_deps = body.depends_on if body.depends_on is not None else json.loads(task.depends_on or "[]")
    if body.title is not None or body.depends_on is not None:
        check_dependencies(db, project_id, new_title, new_deps, exclude_id=task.id)

    task.title = new_title
    task.depends_on = json.dumps(new_deps)
    if body.description is not None:
        task.description = body.description
    if body.estimate_hours is not None:
        check_hours(body.estimate_hours)
        task.estimate_hours = body.estimate_hours
    if body.priority is not None:
        task.priority = clean_priority(body.priority)
    if body.role is not None:
        task.role = body.role
    if task.status == "AI-Generated":
        task.status = "Edited"
    db.commit()
    db.refresh(task)
    return to_out(task)


@router.post("/{project_id}/tasks/{task_id}/accept", response_model=TaskOut)
def accept_task(project_id: int, task_id: int, db: Session = Depends(get_db)):
    task = get_task_or_404(project_id, task_id, db)
    task.status = "Accepted"
    db.commit()
    db.refresh(task)
    return to_out(task)


@router.post("/{project_id}/tasks/{task_id}/reject", response_model=TaskOut)
def reject_task(project_id: int, task_id: int, db: Session = Depends(get_db)):
    task = get_task_or_404(project_id, task_id, db)
    task.status = "Rejected"
    db.commit()
    db.refresh(task)
    return to_out(task)


@router.delete("/{project_id}/tasks/{task_id}", status_code=204)
def delete_task(project_id: int, task_id: int, db: Session = Depends(get_db)):
    task = get_task_or_404(project_id, task_id, db)
    db.delete(task)
    db.commit()


@router.post("/{project_id}/modules/{module_id}/tasks/regenerate", response_model=list[TaskOut], status_code=201)
def regenerate_module_tasks(project_id: int, module_id: int, db: Session = Depends(get_db)):
    project = get_project_or_404(project_id, db)
    module = (
        db.query(ProjectModule)
        .filter(ProjectModule.id == module_id, ProjectModule.project_id == project_id)
        .first()
    )
    if not module or module.status == "Rejected":
        raise HTTPException(status_code=404, detail="Module not found or rejected")
    if module.status == "AI-Generated":
        raise HTTPException(status_code=400, detail="Accept this module before generating its tasks")

    roles = project_roles(project)
    items = generate_tasks(
        [{"id": module.id, "name": module.name, "description": module.description, "priority": module.priority}],
        roles=roles,
    )
    items = [i for i in items if i["module_id"] == module_id]
    if not items:
        raise HTTPException(status_code=502, detail="AI did not return tasks, try again")

    kept = (
        db.query(ProjectTask)
        .filter(ProjectTask.project_id == project_id)
        .filter(~((ProjectTask.module_id == module_id) & (ProjectTask.status == "AI-Generated")))
        .all()
    )
    taken = {t.title for t in kept}
    items = [i for i in items if i["title"] not in taken]

    titles = {i["title"] for i in items}
    graph = {}
    for i in items:
        i["depends_on"] = [d for d in i["depends_on"] if d in titles and d != i["title"]]
        graph[i["title"]] = i["depends_on"]
    for i in items:
        if has_cycle(graph, i["title"]):
            i["depends_on"] = []
            graph[i["title"]] = []

    db.query(ProjectTask).filter(
        ProjectTask.project_id == project_id,
        ProjectTask.module_id == module_id,
        ProjectTask.status == "AI-Generated",
    ).delete(synchronize_session=False)

    saved = []
    for item in items:
        task = ProjectTask(
            project_id=project_id,
            module_id=module_id,
            title=item["title"],
            description=item["description"],
            estimate_hours=item["estimate_hours"],
            priority=item["priority"],
            status="AI-Generated",
            depends_on=json.dumps(item["depends_on"]),
            role=item.get("role_key") or None,
        )
        db.add(task)
        saved.append(task)
    db.commit()

    everything = db.query(ProjectTask).filter(ProjectTask.project_id == project_id).all()
    live = {t.title for t in everything}
    for t in everything:
        deps = json.loads(t.depends_on or "[]")
        fixed = [d for d in deps if d in live]
        if fixed != deps:
            t.depends_on = json.dumps(fixed)
    db.commit()

    for task in saved:
        db.refresh(task)
    return [to_out(t) for t in saved]


def check_hours(value):
    if value is None:
        return
    try:
        hours = int(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Estimate hours must be a number")
    if hours < 1 or hours > 40:
        raise HTTPException(status_code=400, detail="Estimate hours must be between 1 and 40")
