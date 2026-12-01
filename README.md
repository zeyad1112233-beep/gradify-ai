# Gradify AI

AI backend for Gradify, a project-planning workspace. It reads a Software Requirements Specification (SRS) and turns it into an analysis, modules, tasks, a dated roadmap, project insights and recommendations. It also gives a chat assistant (RAG over the SRS) and meeting summaries with action items.

Built with FastAPI, SQLAlchemy and Google Gemini.

## Features

- SRS upload (PDF/text, 25 MB limit), preview and replace
- Project analysis (overview, features, risks) with manual editing
- Module generation (8 to 12 modules, linked to requirements)
- Task generation (3 to 6 tasks per module, hours, priority, dependencies)
- Per-module task regeneration
- Roadmap with dates, critical path, manual date edits and PDF export
- Chat assistant with sessions, history, sources and suggested questions (RAG over SRS chunks)
- Meetings: summary, decisions, action items, search, convert action items to tasks
- Recommendations: generate, save, accept / reject / review / dismiss
- Project insights

## Project structure

```
app/
  main.py          FastAPI app and CORS
  config.py        environment settings
  models.py        SQLAlchemy models
  routers/         API endpoints
  services/        business logic and LLM calls (llm.py)
```

## Requirements

- Python 3.11
- A Gemini API key
- (Optional, free) a Groq API key as an automatic fallback

## Setup

```
git clone https://github.com/zeyad1112233-beep/gradify-ai.git
cd gradify-ai
conda create -n gradify python=3.11
conda activate gradify
pip install -r requirements.txt
```

Create a `.env` file in the project root (never commit it):

```
DATABASE_URL=sqlite:///./gradify.db
GEMINI_API_KEY=your_key
GEMINI_MODEL=gemini-3.5-flash
GROQ_API_KEY=your_key_optional
```

## Run

```
uvicorn app.main:app --reload
```

Interactive docs: http://127.0.0.1:8000/docs

## Main endpoints

Base path: `/api/v1/projects/{project_id}`

| Area | Endpoint |
| --- | --- |
| SRS | POST /srs, GET /srs, PUT /srs, GET /srs/preview, POST /srs/chunks |
| Analysis | POST /analyze, PATCH /analysis |
| Modules | POST /modules/generate |
| Tasks | POST /tasks/generate, POST /modules/{id}/tasks/regenerate |
| Roadmap | GET /roadmap, PATCH /roadmap/tasks/{id}, GET /roadmap/export |
| Chat | POST /chat, GET /chat/sessions, GET /chat/history, GET /chat/suggestions |
| Meetings | POST /meetings, GET /meetings, GET /meetings/{id}, POST /meetings/{id}/action-items/to-tasks |
| Recommendations | POST /recommendations/generate, GET /recommendations/saved, PATCH to accept / reject / review / dismiss |
| Insights | POST /insights/generate |

Check the Swagger page (/docs) for the exact paths and request bodies.

## Typical flow

1. Upload the SRS
2. Create chunks (POST /srs/chunks) and run analyze
3. Generate modules, then tasks
4. Open the roadmap and export it as PDF
5. Use chat, meetings, recommendations and insights

Note: replacing the SRS does not refresh chunks or analysis. Run chunks and analyze again.

## LLM behavior

- Gemini is called in JSON mode with low temperature.
- Failed or invalid answers are retried automatically.
- If Gemini fails, the request switches to Groq (free) when GROQ_API_KEY is set.

## Known limitations

- Editing a roadmap date changes only that task, not its dependents.
- Accepting a recommendation records the decision. It does not change the plan automatically.

## Team

AI and backend: Zeyad Ahmed
