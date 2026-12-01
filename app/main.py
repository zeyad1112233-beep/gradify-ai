from fastapi import FastAPI

app = FastAPI(title="Gradify AI")


@app.get("/")
async def root():
    return {"message": "Gradify AI is running"}


@app.get("/health")
async def health():
    return {"status": "ok"}