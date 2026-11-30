from fastapi import FastAPI

app = FastAPI(title="Gradify AI")


@app.get("/")
def root():
    return {"message": "Gradify AI is running"}


@app.get("/health")
def health():
    return {"status": "ok"}