from fastapi import FastAPI

from app import models
from app.database import Base, engine
from app.routers import documentation, projects, srs, analyzer, modules, tasks, roadmap, chat, meetings, recommendations, insights, idea
from fastapi.middleware.cors import CORSMiddleware


Base.metadata.create_all(bind=engine)

app = FastAPI(title="Gradify AI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(projects.router)
app.include_router(srs.router)
app.include_router(analyzer.router)
app.include_router(modules.router)
app.include_router(tasks.router)
app.include_router(roadmap.router)
app.include_router(chat.router)
app.include_router(meetings.router)
app.include_router(recommendations.router)
app.include_router(insights.router)
app.include_router(idea.router)


@app.get("/")
async def root():
    return {"message": "Gradify AI is running"}


@app.get("/health")
async def health():
    return {"status": "ok"}
# GRADIFY_UI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
app.mount("/static", StaticFiles(directory="static"), name="static")
@app.get("/ui", include_in_schema=False)
def gradify_ui():
    return FileResponse("static/index.html")


@app.middleware("http")
async def _ai_workspace_alias(request, call_next):
    if request.scope["path"].startswith("/api/ai-workspace/"):
        request.scope["path"] = request.scope["path"].replace("/api/ai-workspace/", "/api/v1/", 1)
    return await call_next(request)


from app.routers.ui_builder import router as _ui_router

app.include_router(_ui_router)
app.include_router(documentation.router)
